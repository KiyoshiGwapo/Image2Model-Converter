"""Phase 7 tests: render the model with its material values to a PNG."""

from __future__ import annotations

import io
import json

import numpy as np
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


def prepare(client: TestClient) -> tuple[str, dict]:
    """Upload an image and build a small model."""
    data = shapes_image()
    upload = client.post(
        "/api/uploads", files={"file": ("shapes.png", data, "image/png")}
    )
    assert upload.status_code == 201, upload.text
    upload_id = upload.json()["id"]
    assert client.post(f"/api/uploads/{upload_id}/analyze").status_code == 200
    model = client.post(f"/api/uploads/{upload_id}/model?resolution=48")
    assert model.status_code == 200, model.text
    return upload_id, model.json()


def render_body(model: dict, **overrides) -> dict:
    body = {
        "model_id": model["id"],
        "materials": {
            "p01": {"colour": "#11aa33", "roughness": 0.2, "metalness": 0.10},
            "p02": {"colour": "#cccccc", "roughness": 0.9, "metalness": 0.0},
        },
        "width": 320,
        "height": 240,
        "view": "front",
    }
    body.update(overrides)
    return body


def test_render_saves_a_real_png_and_its_facts(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        response = client.post(
            f"/api/uploads/{upload_id}/render", json=render_body(model)
        )

        assert response.status_code == 201, response.text
        render = response.json()
        assert render["width"] == 320 and render["height"] == 240
        assert render["model_id"] == model["id"]
        assert render["view"] == "front"
        assert render["parts"] == 2
        assert render["triangles"] == model["statistics"]["triangles"]
        assert render["image_url"] == f"/api/renders/{render['id']}/image"
        assert render["materials"]["p01"]["colour"] == "#11aa33"
        assert render["duration_ms"] >= 0

        folder = storage / "renders" / render["id"]
        saved = json.loads((folder / "render.json").read_text(encoding="utf-8"))
        assert saved["materials"]["p02"]["roughness"] == 0.9
        assert (folder / "render.png").is_file()

        with Image.open(folder / "render.png") as image:
            assert image.size == (320, 240)
            assert image.mode == "RGB"
            pixels = np.asarray(image.convert("RGB")).reshape(-1, 3)

        # The image is not blank: a background plus the shaded model colours.
        colours = np.unique(pixels, axis=0)
        assert len(colours) > 200
        greenish = (pixels[:, 1] > pixels[:, 0] + 20) & (pixels[:, 1] > pixels[:, 2] + 20)
        assert greenish.sum() > 50, "the green material must show on the model"

        # The original upload is never changed.
        original = next((storage / "uploads" / upload_id).glob("original.*"))
        assert original.read_bytes() == shapes_image()


def test_render_image_and_list_endpoints(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        first = client.post(
            f"/api/uploads/{upload_id}/render", json=render_body(model, view="front")
        ).json()
        second = client.post(
            f"/api/uploads/{upload_id}/render", json=render_body(model, view="default")
        ).json()

        image = client.get(f"/api/renders/{first['id']}/image")
        facts = client.get(f"/api/renders/{first['id']}")
        listing = client.get("/api/renders")

    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert facts.status_code == 200
    assert facts.json()["id"] == first["id"]
    assert facts.json()["view"] == "front"
    assert listing.status_code == 200
    ids = [item["id"] for item in listing.json()["renders"]]
    assert ids[:2] == [second["id"], first["id"]]
    assert "materials" not in listing.json()["renders"][0]


def test_missing_materials_use_the_part_colour(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        response = client.post(
            f"/api/uploads/{upload_id}/render",
            json=render_body(model, materials={}),
        )

    assert response.status_code == 201, response.text
    materials = response.json()["materials"]
    part_colour = {part["id"]: part["colour"] for part in model["parts"]}
    assert materials["p01"]["colour"] == part_colour["p01"].lower()
    assert materials["p02"]["roughness"] == pytest.approx(0.45)


@pytest.mark.parametrize("view", ["front", "back", "left", "right", "top", "bottom", "default"])
def test_every_view_renders(storage, view) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        response = client.post(
            f"/api/uploads/{upload_id}/render",
            json=render_body(model, view=view, width=256, height=256),
        )

    assert response.status_code == 201, response.text
    assert response.json()["view"] == view


@pytest.mark.parametrize("render_id", ["missing", "0" * 32, "NOT-A-RENDER-ID"])
def test_unknown_render_returns_404(storage, render_id) -> None:
    with TestClient(app) as client:
        assert client.get(f"/api/renders/{render_id}").status_code == 404
        assert client.get(f"/api/renders/{render_id}/image").status_code == 404


def test_bad_render_requests_are_rejected(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        second_upload, _ = prepare(client)

        bad_view = client.post(
            f"/api/uploads/{upload_id}/render", json=render_body(model, view="inside")
        )
        small = client.post(
            f"/api/uploads/{upload_id}/render", json=render_body(model, width=64)
        )
        huge = client.post(
            f"/api/uploads/{upload_id}/render",
            json=render_body(model, width=2560, height=2560),
        )
        missing_model = client.post(
            f"/api/uploads/{upload_id}/render",
            json=render_body(model, model_id="0" * 32),
        )
        wrong_upload = client.post(
            f"/api/uploads/{second_upload}/render", json=render_body(model)
        )
        bad_colour = client.post(
            f"/api/uploads/{upload_id}/render",
            json=render_body(
                model, materials={"p01": {"colour": "green", "roughness": 0.5, "metalness": 0}}
            ),
        )

    assert bad_view.status_code == 422
    assert small.status_code == 422
    # Too many pixels is a render error from the service, not a field error.
    assert huge.status_code == 400
    assert bad_colour.status_code == 422
    assert missing_model.status_code == 400
    assert wrong_upload.status_code == 400
    assert "does not belong" in wrong_upload.json()["detail"]
