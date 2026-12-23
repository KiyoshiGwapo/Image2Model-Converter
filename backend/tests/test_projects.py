"""Phase 6 tests: project save, list and open."""

from __future__ import annotations

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.main import app
from backend.utils import file_manager


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Send all files of a test to a temporary storage folder."""
    root = tmp_path / "storage"
    (root / "uploads").mkdir(parents=True)
    monkeypatch.setattr(file_manager, "STORAGE_DIR", root)
    return root


def shapes_image() -> bytes:
    """A white image with a red ellipse and a blue rectangle."""
    image = Image.new("RGB", (240, 180), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.ellipse((30, 40, 110, 140), fill=(220, 40, 40))
    draw.rectangle((150, 50, 210, 130), fill=(30, 60, 220))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def prepare(client: TestClient, *, analyze: bool = True) -> tuple[str, dict]:
    """Upload an image and build a model. Returns the upload id and the model."""
    data = shapes_image()
    upload = client.post(
        "/api/uploads", files={"file": ("shapes.png", data, "image/png")}
    )
    assert upload.status_code == 201, upload.text
    upload_id = upload.json()["id"]
    if analyze:
        assert client.post(f"/api/uploads/{upload_id}/analyze").status_code == 200
    model = client.post(f"/api/uploads/{upload_id}/model")
    assert model.status_code == 200, model.text
    return upload_id, model.json()


def save_body(upload_id: str, model: dict, **overrides) -> dict:
    body = {
        "name": "Shapes study",
        "upload_id": upload_id,
        "model_id": model["id"],
        "materials": {
            "p01": {"colour": "#112233", "roughness": 0.2, "metalness": 0.7},
        },
        "selected_part": "p01",
        "history": [
            {
                "label": "Colour change",
                "partId": "p01",
                "before": {"colour": "#d63e3a", "roughness": 0.45, "metalness": 0.05},
                "after": {"colour": "#112233", "roughness": 0.2, "metalness": 0.7},
            }
        ],
        "history_index": 0,
    }
    body.update(overrides)
    return body


def test_save_project_writes_image_analysis_model_and_edits(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        response = client.post("/api/projects", json=save_body(upload_id, model))

    assert response.status_code == 201, response.text
    project = response.json()
    assert project["name"] == "Shapes study"
    assert project["parts"] == 2
    assert project["components"] == 2

    folder = storage / "projects" / project["id"]
    data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    assert data["materials"]["p01"]["colour"] == "#112233"
    assert data["selected_part"] == "p01"
    assert data["history"][0]["label"] == "Colour change"
    assert data["history_index"] == 0
    assert (folder / data["image"]["path"]).read_bytes() == shapes_image()
    assert (folder / "analysis.json").is_file()
    assert (folder / "masks" / "c01.png").is_file()
    assert (folder / "model" / "model.json").is_file()
    assert (folder / "model" / "parts" / "p01.npz").is_file()
    assert data["model"]["statistics"]["parts"] == 2


def test_projects_are_listed_newest_first(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        first = client.post("/api/projects", json=save_body(upload_id, model)).json()
        second = client.post(
            "/api/projects", json=save_body(upload_id, model, name="Second study")
        ).json()
        listing = client.get("/api/projects")

    assert listing.status_code == 200
    ids = [item["id"] for item in listing.json()["projects"]]
    assert ids[:2] == [second["id"], first["id"]]
    assert listing.json()["projects"][0]["triangles"] > 0


def test_save_over_a_project_keeps_created_at(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        created = client.post("/api/projects", json=save_body(upload_id, model)).json()
        updated = client.put(
            f"/api/projects/{created['id']}",
            json=save_body(
                upload_id,
                model,
                name="Renamed study",
                materials={
                    "p01": {"colour": "#445566", "roughness": 0.6, "metalness": 0.1},
                    "p02": {"colour": "#778899", "roughness": 0.3, "metalness": 0.0},
                },
            ),
        )

    assert updated.status_code == 200, updated.text
    project = updated.json()
    assert project["id"] == created["id"]
    assert project["name"] == "Renamed study"
    data = json.loads(
        (storage / "projects" / created["id"] / "project.json").read_text(encoding="utf-8")
    )
    assert data["created_at"] == project["created_at"]
    assert set(data["materials"]) == {"p01", "p02"}


def test_open_project_restores_image_analysis_model_and_edits(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        project = client.post("/api/projects", json=save_body(upload_id, model)).json()

        before = len(list((storage / "uploads").iterdir()))
        response = client.post(f"/api/projects/{project['id']}/open")

        assert response.status_code == 200, response.text
        opened = response.json()
        new_upload = opened["upload"]["id"]
        new_model = opened["model"]["id"]

        assert new_upload != upload_id
        assert new_model != model["id"]
        assert opened["upload"]["file_url"] == f"/api/uploads/{new_upload}/file"
        assert opened["analysis"]["upload_id"] == new_upload
        assert opened["analysis"]["overlay_url"].endswith(f"/uploads/{new_upload}/analysis/overlay")
        assert all(new_upload in part["mask_url"] for part in opened["analysis"]["components"])
        assert opened["model"]["upload_id"] == new_upload
        assert all(
            part["geometry_url"].startswith(f"/api/models/{new_model}/")
            for part in opened["model"]["parts"]
        )
        assert opened["state"]["selected_part"] == "p01"
        assert opened["state"]["materials"]["p01"]["colour"] == "#112233"
        assert opened["state"]["history_index"] == 0

        assert len(list((storage / "uploads").iterdir())) == before + 1

        # The restored upload and model work through the normal endpoints.
        image = client.get(f"/api/uploads/{new_upload}/file")
        analysis = client.get(f"/api/uploads/{new_upload}/analysis")
        geometry = client.get(opened["model"]["parts"][0]["geometry_url"])

    assert image.status_code == 200
    assert image.content == shapes_image()
    assert analysis.status_code == 200
    assert geometry.status_code == 200
    assert len(geometry.json()["vertices"]) > 0


def test_project_image_endpoint_serves_the_saved_image(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        project = client.post("/api/projects", json=save_body(upload_id, model)).json()
        response = client.get(f"/api/projects/{project['id']}/image")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == shapes_image()


def test_save_with_unknown_ids_is_rejected(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        missing_upload = client.post("/api/projects", json=save_body("0" * 32, model))
        missing_model = client.post(
            "/api/projects", json=save_body(upload_id, {**model, "id": "0" * 32})
        )

    assert missing_upload.status_code == 400
    assert missing_model.status_code == 400


def test_model_of_another_upload_is_rejected(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        second_upload, second_model = prepare(client)
        response = client.post(
            "/api/projects",
            json=save_body(second_upload, model),
        )

    assert response.status_code == 400
    assert "does not belong" in response.json()["detail"]


def test_unknown_parts_are_dropped_from_the_saved_state(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        project = client.post(
            "/api/projects",
            json=save_body(
                upload_id,
                model,
                materials={
                    "p99": {"colour": "#ffffff", "roughness": 0.5, "metalness": 0.5}
                },
                selected_part=None,
                history_index=5,
            ),
        )
        data = client.get(f"/api/projects/{project.json()['id']}")

    assert data.status_code == 200
    saved = data.json()
    assert saved["materials"] == {}
    assert saved["selected_part"] is None
    assert saved["history_index"] == 0


@pytest.mark.parametrize("project_id", ["missing", "0" * 32, "NOT-A-PROJECT-ID"])
def test_unknown_project_returns_404(storage, project_id) -> None:
    with TestClient(app) as client:
        assert client.get(f"/api/projects/{project_id}").status_code == 404
        assert client.post(f"/api/projects/{project_id}/open").status_code == 404
        assert client.put(f"/api/projects/{project_id}", json={}).status_code in {404, 422}


def test_bad_save_body_is_rejected(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        body = save_body(
            upload_id, model, materials={"p01": {"colour": "red", "roughness": 2, "metalness": 0}}
        )
        response = client.post("/api/projects", json=body)
        empty_name = client.post("/api/projects", json=save_body(upload_id, model, name=""))

    assert response.status_code == 422
    assert empty_name.status_code == 422
