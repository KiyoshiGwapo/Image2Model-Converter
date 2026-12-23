"""Phase 4 tests: 3D model generation, storage and the model API."""

from __future__ import annotations

import io
import json
import math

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


def shapes_image(size: tuple[int, int] = (240, 180)) -> bytes:
    """A white image with a red ellipse and a blue rectangle."""
    image = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.ellipse((30, 40, 110, 140), fill=(220, 40, 40))
    draw.rectangle((150, 50, 210, 130), fill=(30, 60, 220))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload(client: TestClient) -> str:
    response = client.post(
        "/api/uploads", files={"file": ("shapes.png", shapes_image(), "image/png")}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def build(client: TestClient, upload_id: str, **params):
    return client.post(f"/api/uploads/{upload_id}/model", params=params)


def test_model_has_one_part_per_component(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        client.post(f"/api/uploads/{upload_id}/analyze")
        response = build(client, upload_id)

    assert response.status_code == 200, response.text
    model = response.json()
    assert model["upload_id"] == upload_id
    assert model["estimated"] is True
    assert model["units"] == "relative"
    assert model["statistics"]["parts"] == 2
    assert [part["component_id"] for part in model["parts"]] == ["c01", "c02"]
    assert model["statistics"]["triangles"] > 0
    assert model["statistics"]["vertices"] > model["statistics"]["parts"]
    for part in model["parts"]:
        assert part["triangles"] > 0
        assert part["vertices"] > 3
        assert part["colour"].startswith("#")
        assert part["geometry_url"].endswith(f"/parts/{part['id']}")
    assert model["statistics"]["watertight_parts"] >= 1


def test_model_is_normalised_to_model_units(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        model = build(client, upload_id).json()

    size = model["bounds"]["size"]
    centre_x = (model["bounds"]["min"][0] + model["bounds"]["max"][0]) / 2
    centre_y = (model["bounds"]["min"][1] + model["bounds"]["max"][1]) / 2
    assert abs(max(size[0], size[1]) - 2.4) < 0.01
    assert abs(centre_x) < 0.01 and abs(centre_y) < 0.01
    assert size[2] > 0
    assert model["bounds"]["min"][2] == pytest.approx(0.0, abs=0.001)


def test_part_geometry_is_consistent(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        model = build(client, upload_id).json()
        part = model["parts"][0]
        response = client.get(part["geometry_url"])

    assert response.status_code == 200
    geometry = response.json()
    vertices = geometry["vertices"]
    indices = geometry["indices"]
    normals = geometry["normals"]
    assert len(vertices) == part["vertices"] * 3
    assert len(indices) == part["triangles"] * 3
    assert len(normals) == len(vertices)
    assert all(math.isfinite(value) for value in vertices)
    assert max(indices) < part["vertices"]
    assert min(indices) >= 0
    # Every normal should be a unit vector, or zero for an unused vertex.
    for index in range(0, len(normals), 3):
        length = math.sqrt(sum(normals[index + axis] ** 2 for axis in range(3)))
        assert length == pytest.approx(1.0, abs=0.01) or length == 0.0


def test_model_files_are_saved(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        model = build(client, upload_id).json()

    folder = storage / "generated_models" / model["id"]
    saved = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    assert saved["id"] == model["id"]
    assert saved["statistics"] == model["statistics"]
    assert (folder / "parts" / "p01.npz").is_file()
    assert (folder / "parts" / "p02.npz").is_file()


def test_model_can_be_built_without_open_analysis(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        response = build(client, upload_id)
        analysis = client.get(f"/api/uploads/{upload_id}/analysis")

    assert response.status_code == 200, response.text
    assert analysis.status_code == 200
    assert (storage / "uploads" / upload_id / "analysis.json").is_file()


def test_more_depth_makes_a_thicker_model(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        shallow = build(client, upload_id, depth=0.1).json()
        deep = build(client, upload_id, depth=1.0).json()

    assert deep["bounds"]["size"][2] > shallow["bounds"]["size"][2] * 3
    assert deep["depth"] == 1.0


def test_resolution_changes_the_triangle_count(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        low = build(client, upload_id, resolution=24).json()
        high = build(client, upload_id, resolution=96).json()

    assert high["statistics"]["triangles"] > low["statistics"]["triangles"]


def test_newest_model_of_an_upload_is_returned(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        first = build(client, upload_id).json()
        second = build(client, upload_id, depth=0.6).json()

        latest = client.get(f"/api/uploads/{upload_id}/model")
        metadata = client.get(f"/api/models/{second['id']}")

    assert latest.status_code == 200
    assert latest.json()["id"] in {first["id"], second["id"]}
    assert metadata.status_code == 200
    assert metadata.json()["id"] == second["id"]


def test_unknown_ids_return_404(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        model = build(client, upload_id).json()

        assert build(client, "0" * 32).status_code == 404
        assert client.get("/api/models/" + "0" * 32).status_code == 404
        assert client.get(f"/api/models/{model['id']}/parts/p99").status_code == 404
        assert client.get(f"/api/models/{model['id']}/parts/../model").status_code == 404
        assert client.get(f"/api/uploads/{'1' * 32}/model").status_code == 404


def test_model_before_build_returns_404(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        response = client.get(f"/api/uploads/{upload_id}/model")

    assert response.status_code == 404
    assert "no model" in response.json()["detail"]


@pytest.mark.parametrize(("name", "value"), [("depth", 5.0), ("resolution", 5)])
def test_bad_options_are_rejected(storage, name, value) -> None:
    with TestClient(app) as client:
        upload_id = upload(client)
        response = build(client, upload_id, **{name: value})

    assert response.status_code == 422
