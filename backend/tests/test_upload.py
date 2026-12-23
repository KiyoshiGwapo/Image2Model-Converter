"""Phase 2 tests: image upload, validation, storage and metadata."""

from __future__ import annotations

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.config import Settings
from backend.main import app
from backend.modules.image_upload.validator import UploadValidationError, inspect_image
from backend.utils import file_manager


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Send all uploads of a test to a temporary storage folder."""
    root = tmp_path / "storage"
    (root / "uploads").mkdir(parents=True)
    monkeypatch.setattr(file_manager, "STORAGE_DIR", root)
    return root


def make_image(fmt: str, size: tuple[int, int] = (64, 48), mode: str = "RGB") -> bytes:
    buffer = io.BytesIO()
    color = (200, 60, 60, 128) if mode == "RGBA" else (200, 60, 60)
    Image.new(mode, size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def post_image(client: TestClient, data: bytes, name: str, mime: str = "image/png"):
    return client.post("/api/uploads", files={"file": (name, data, mime)})


def test_upload_png_keeps_bytes_and_reports_metadata(storage) -> None:
    data = make_image("PNG", size=(80, 60), mode="RGBA")
    with TestClient(app) as client:
        response = post_image(client, data, "my photo.png")

    assert response.status_code == 201, response.text
    record = response.json()
    assert record["format"] == "PNG"
    assert record["mime_type"] == "image/png"
    assert (record["width"], record["height"]) == (80, 60)
    assert record["has_alpha"] is True
    assert record["file_size"] == len(data)
    assert record["original_filename"] == "my_photo.png"
    assert record["file_url"] == f"/api/uploads/{record['id']}/file"

    folder = storage / "uploads" / record["id"]
    assert (folder / "original.png").read_bytes() == data
    saved = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    assert saved["sha256"] == record["sha256"]


@pytest.mark.parametrize(
    ("fmt", "name", "mime", "stored"),
    [
        ("JPEG", "photo.jpg", "image/jpeg", "original.jpg"),
        ("WEBP", "photo.webp", "image/webp", "original.webp"),
    ],
)
def test_upload_accepts_jpeg_and_webp(storage, fmt, name, mime, stored) -> None:
    data = make_image(fmt)
    with TestClient(app) as client:
        response = post_image(client, data, name, mime)

    assert response.status_code == 201, response.text
    record = response.json()
    assert record["format"] == fmt
    assert (storage / "uploads" / record["id"] / stored).is_file()


def test_uploaded_file_is_served_and_metadata_is_returned(storage) -> None:
    data = make_image("PNG", size=(32, 24))
    with TestClient(app) as client:
        upload_id = post_image(client, data, "small.png").json()["id"]

        metadata = client.get(f"/api/uploads/{upload_id}")
        image = client.get(f"/api/uploads/{upload_id}/file")
        listing = client.get("/api/uploads")

    assert metadata.status_code == 200
    assert metadata.json()["id"] == upload_id
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content == data
    assert upload_id in [item["id"] for item in listing.json()["uploads"]]


def test_upload_rejects_wrong_extension(storage) -> None:
    with TestClient(app) as client:
        response = post_image(client, make_image("PNG"), "notes.txt", "text/plain")

    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]
    assert not any((storage / "uploads").iterdir())


def test_upload_rejects_renamed_non_image(storage) -> None:
    with TestClient(app) as client:
        response = post_image(client, b"this is not an image", "fake.png")

    assert response.status_code == 400
    assert "not a valid image" in response.json()["detail"]


def test_upload_rejects_empty_file(storage) -> None:
    with TestClient(app) as client:
        response = post_image(client, b"", "empty.png")

    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_rejects_file_over_the_limit(storage, monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.api.upload_routes.get_settings",
        lambda: Settings(max_upload_mb=1),
    )
    big = b"\x89PNG\r\n\x1a\n" + b"0" * (1024 * 1024 + 10)
    with TestClient(app) as client:
        response = post_image(client, big, "big.png")

    assert response.status_code == 413
    assert "larger than the 1 MB limit" in response.json()["detail"]


def test_png_named_jpg_is_saved_with_the_real_format(storage) -> None:
    data = make_image("PNG")
    with TestClient(app) as client:
        response = post_image(client, data, "renamed.jpg", "image/jpeg")

    assert response.status_code == 201, response.text
    record = response.json()
    assert record["format"] == "PNG"
    assert record["extension_mismatch"] is True
    assert record["stored_name"] == "original.png"


@pytest.mark.parametrize("upload_id", ["missing", "../storage", "0" * 32])
def test_unknown_upload_id_returns_404(storage, upload_id) -> None:
    with TestClient(app) as client:
        assert client.get(f"/api/uploads/{upload_id}").status_code == 404
        assert client.get(f"/api/uploads/{upload_id}/file").status_code == 404


def test_validator_rejects_an_image_that_is_too_wide() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (20_001, 1), (10, 20, 30)).save(buffer, format="PNG")

    with pytest.raises(UploadValidationError, match="maximum side"):
        inspect_image(buffer.getvalue(), "wide.png", max_bytes=10_000_000)


def test_validator_accepts_a_normal_image() -> None:
    info = inspect_image(make_image("PNG", size=(10, 10)), "small.png", max_bytes=1_000_000)

    assert (info.width, info.height) == (10, 10)
    assert info.format == "PNG"
    assert info.has_alpha is False
