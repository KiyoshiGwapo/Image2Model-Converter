"""Phase 3 tests: image analysis, components, masks and the analysis API."""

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


def shapes_image(size: tuple[int, int] = (240, 180)) -> bytes:
    """A white image with a red ellipse and a blue rectangle."""
    image = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.ellipse((30, 40, 110, 140), fill=(220, 40, 40))
    draw.rectangle((150, 50, 210, 130), fill=(30, 60, 220))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def transparent_image() -> bytes:
    """A transparent image with one solid green circle."""
    image = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((20, 20, 100, 100), fill=(40, 200, 90, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload(client: TestClient, data: bytes, name: str = "shapes.png") -> str:
    response = client.post("/api/uploads", files={"file": (name, data, "image/png")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def analyse(client: TestClient, upload_id: str, **params):
    return client.post(f"/api/uploads/{upload_id}/analyze", params=params)


def test_analysis_finds_both_components(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        response = analyse(client, upload_id)

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["upload_id"] == upload_id
    assert (result["image"]["width"], result["image"]["height"]) == (240, 180)
    assert result["background"] == {
        "removed": True,
        "method": "border-colour",
        "colour": "#ffffff",
    }
    assert len(result["components"]) == 2

    first, second = result["components"]
    assert [item["id"] for item in (first, second)] == ["c01", "c02"]
    assert first["role"] == "primary"
    assert second["role"] == "part"
    assert first["area_work_px"] > second["area_work_px"]
    assert first["mean_rgb"][0] > 150 and first["mean_rgb"][2] < 100
    assert second["mean_rgb"][2] > 150 and second["mean_rgb"][0] < 100
    assert 0.0 < result["foreground"]["coverage"] < 1.0


def test_components_carry_polygons_and_sizes(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        result = analyse(client, upload_id).json()

    for component in result["components"]:
        polygon = component["polygon"]
        assert len(polygon) >= 3
        assert all(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 for x, y in polygon)
        assert component["outline_points"] == len(polygon)
        box = component["bbox"]
        assert 0.0 <= box["x"] < 1.0 and 0.0 <= box["y"] < 1.0
        assert box["width"] > 0 and box["height"] > 0
        assert component["bbox_source_px"]["width"] > 0
        assert 0.0 < component["solidity"] <= 1.0
        assert component["area_ratio"] > 0
        assert component["mask_url"].endswith(f"/analysis/masks/{component['id']}")


def test_transparent_png_uses_the_alpha_channel(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, transparent_image(), "circle.png")
        result = analyse(client, upload_id).json()

    assert result["background"]["method"] == "alpha"
    assert len(result["components"]) == 1
    coverage = result["foreground"]["coverage"]
    # A circle of radius 40 in a 120 x 120 frame is about 35 % of the image.
    assert 0.3 < coverage < 0.4


def test_masks_and_overlay_are_png_images(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        result = analyse(client, upload_id).json()

        overlay = client.get(result["overlay_url"])
        first_mask = client.get(result["components"][0]["mask_url"])

    assert overlay.status_code == 200
    assert first_mask.status_code == 200
    assert overlay.headers["content-type"] == "image/png"
    assert first_mask.headers["content-type"] == "image/png"

    overlay_image = Image.open(io.BytesIO(overlay.content))
    mask_image = Image.open(io.BytesIO(first_mask.content))
    assert overlay_image.size == mask_image.size
    assert mask_image.getextrema() == (0, 255)


def test_analysis_is_saved_and_cache_is_used(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        first = analyse(client, upload_id)
        saved = client.get(f"/api/uploads/{upload_id}/analysis")
        cached = analyse(client, upload_id)
        again = analyse(client, upload_id, force="true")

    assert first.status_code == 200
    assert saved.status_code == 200
    assert saved.json()["components"] == first.json()["components"]
    assert cached.json()["analyzed_at"] == first.json()["analyzed_at"]
    assert again.status_code == 200
    assert [item["id"] for item in again.json()["components"]] == ["c01", "c02"]

    folder = storage / "uploads" / upload_id
    assert (folder / "analysis.json").is_file()
    saved_json = json.loads((folder / "analysis.json").read_text(encoding="utf-8"))
    assert saved_json["components"] == again.json()["components"]
    assert (storage / "masks" / upload_id / "c01.png").is_file()
    assert (storage / "masks" / upload_id / "overlay.png").is_file()


def test_analysis_marks_a_plain_image_and_gives_a_warning(storage) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (80, 60), (255, 255, 255)).save(buffer, format="PNG")

    with TestClient(app) as client:
        upload_id = upload(client, buffer.getvalue(), "white.png")
        result = analyse(client, upload_id).json()

    assert result["background"]["removed"] is False
    assert result["background"]["method"] == "none"
    assert result["warnings"]
    assert "whole image" in result["warnings"][0]
    assert result["foreground"]["coverage"] == 1.0


def test_analysis_before_analysis_returns_404(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        response = client.get(f"/api/uploads/{upload_id}/analysis")
        overlay = client.get(f"/api/uploads/{upload_id}/analysis/overlay")

    assert response.status_code == 404
    assert "not analyzed" in response.json()["detail"]
    assert overlay.status_code == 404


def test_analyse_unknown_upload_returns_404(storage) -> None:
    with TestClient(app) as client:
        assert client.post("/api/uploads/" + "0" * 32 + "/analyze").status_code == 404
        assert client.post("/api/uploads/missing/analyze").status_code == 404


@pytest.mark.parametrize("component_id", ["c99", "..%2Foverlay", "overlay", "c1"])
def test_unknown_mask_returns_404(storage, component_id) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        analyse(client, upload_id)
        response = client.get(f"/api/uploads/{upload_id}/analysis/masks/{component_id}")

    assert response.status_code == 404


def test_max_components_limit_is_respected(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        result = analyse(client, upload_id, max_components=1).json()

    assert len(result["components"]) == 1
    assert any("small region" in warning for warning in result["warnings"])


def test_quality_is_reported(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, shapes_image())
        quality = analyse(client, upload_id).json()["quality"]

    assert quality["sharpness"] >= 0
    assert 0 <= quality["brightness"] <= 255
    assert quality["contrast"] >= 0
