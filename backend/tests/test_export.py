"""Phase 8 tests: export the model to GLB, GLTF, OBJ and STL files."""

from __future__ import annotations

import io
import json

import numpy as np
import pytest
import trimesh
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


def export_body(model: dict, **overrides) -> dict:
    body = {
        "model_id": model["id"],
        "materials": {
            "p01": {"colour": "#11aa33", "roughness": 0.2, "metalness": 0.10},
            "p02": {"colour": "#cccccc", "roughness": 0.9, "metalness": 0.0},
        },
    }
    body.update(overrides)
    return body


def test_export_writes_four_real_formats(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        response = client.post(
            f"/api/uploads/{upload_id}/export", json=export_body(model)
        )

        assert response.status_code == 201, response.text
        exported = response.json()
        assert exported["model_id"] == model["id"]
        assert exported["parts"] == 2
        assert exported["triangles"] == model["statistics"]["triangles"]
        assert exported["formats"] == ["glb", "gltf", "obj", "mtl", "stl"]

        folder = storage / "exports" / exported["id"]
        saved = json.loads((folder / "export.json").read_text(encoding="utf-8"))
        assert saved["materials"]["p01"]["colour"] == "#11aa33"
        for name in ("model.glb", "model.gltf", "model.obj", "model.mtl", "model.stl"):
            assert (folder / name).is_file(), name
            assert (folder / name).stat().st_size > 100, name

        # GLB is a real binary glTF container.
        glb = (folder / "model.glb").read_bytes()
        assert glb[:4] == b"glTF"
        assert int.from_bytes(glb[4:8], "little") == 2
        assert int.from_bytes(glb[8:12], "little") == len(glb)

        # GLTF is one JSON file that loads back with the two parts.
        gltf = json.loads((folder / "model.gltf").read_text(encoding="utf-8"))
        assert gltf["asset"]["version"] == "2.0"
        assert len(gltf["meshes"]) == 2
        colours = [
            material["pbrMetallicRoughness"]["baseColorFactor"]
            for material in gltf["materials"]
        ]
        # #11aa33 in linear space is about (0.006, 0.40, 0.03).
        assert any(abs(colour[1] - 0.40) < 0.03 for colour in colours), colours
        assert all(len(buffer.get("uri", "")) > 0 for buffer in gltf["buffers"])

        # OBJ holds the vertices, the faces and the material names.
        obj = (folder / "model.obj").read_text(encoding="utf-8")
        assert "mtllib model.mtl" in obj
        assert "usemtl p01" in obj and "usemtl p02" in obj
        assert obj.count("\nv ") == model["statistics"]["vertices"]
        assert obj.count("\nf ") == model["statistics"]["triangles"]
        assert len(trimesh.load(folder / "model.obj").geometry) == 2

        # MTL holds the colour that the browser sent.
        mtl = (folder / "model.mtl").read_text(encoding="utf-8")
        assert "newmtl p01" in mtl
        assert "Kd 0.066667 0.666667 0.200000" in mtl

        # STL has no colours, so it holds the shape only.
        stl = (folder / "model.stl").read_bytes()
        assert len(stl) == 84 + 50 * model["statistics"]["triangles"]
        loaded = trimesh.load(folder / "model.stl")
        assert len(loaded.faces) == model["statistics"]["triangles"]

        # The original upload is never changed.
        original = next((storage / "uploads" / upload_id).glob("original.*"))
        assert original.read_bytes() == shapes_image()


def test_export_files_download_and_list(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        first = client.post(
            f"/api/uploads/{upload_id}/export", json=export_body(model)
        ).json()

        downloads = {
            item["format"]: client.get(item["download_url"])
            for item in first["files"]
        }
        facts = client.get(f"/api/exports/{first['id']}")
        listing = client.get("/api/exports")

    assert facts.status_code == 200
    assert facts.json()["id"] == first["id"]
    assert listing.status_code == 200
    assert listing.json()["exports"][0]["id"] == first["id"]
    assert "materials" not in listing.json()["exports"][0]

    assert downloads["glb"].status_code == 200
    assert downloads["glb"].content[:4] == b"glTF"
    assert downloads["stl"].content[:80].startswith(b"Image3D") or len(
        downloads["stl"].content
    ) > 84
    assert downloads["gltf"].json()["asset"]["version"] == "2.0"
    assert "usemtl p01" in downloads["obj"].text
    assert "newmtl p02" in downloads["mtl"].text
    assert "attachment" in downloads["glb"].headers["content-disposition"]


@pytest.mark.parametrize(
    "name",
    ["missing.glb", "model.txt", "../export.json", "..%2Fexport.json", "model"],
)
def test_unknown_export_file_returns_404(storage, name) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        exported = client.post(
            f"/api/uploads/{upload_id}/export", json=export_body(model)
        ).json()
        response = client.get(f"/api/exports/{exported['id']}/files/{name}")

    assert response.status_code == 404


@pytest.mark.parametrize("export_id", ["missing", "0" * 32, "NOT-AN-EXPORT-ID"])
def test_unknown_export_returns_404(storage, export_id) -> None:
    with TestClient(app) as client:
        assert client.get(f"/api/exports/{export_id}").status_code == 404


def test_bad_export_requests_are_rejected(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        second_upload, _ = prepare(client)

        missing_model = client.post(
            f"/api/uploads/{upload_id}/export",
            json=export_body(model, model_id="0" * 32),
        )
        wrong_upload = client.post(
            f"/api/uploads/{second_upload}/export", json=export_body(model)
        )
        bad_colour = client.post(
            f"/api/uploads/{upload_id}/export",
            json=export_body(
                model,
                materials={"p01": {"colour": "green", "roughness": 0.5, "metalness": 0}},
            ),
        )
        empty_model = client.post(
            f"/api/uploads/{upload_id}/export", json={"model_id": ""}
        )

    assert missing_model.status_code == 400
    assert wrong_upload.status_code == 400
    assert "does not belong" in wrong_upload.json()["detail"]
    assert bad_colour.status_code == 422
    assert empty_model.status_code == 422


def test_missing_materials_use_the_part_colour(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        response = client.post(
            f"/api/uploads/{upload_id}/export",
            json=export_body(model, materials={}),
        )

    assert response.status_code == 201, response.text
    materials = response.json()["materials"]
    part_colour = {part["id"]: part["colour"] for part in model["parts"]}
    assert materials["p01"]["colour"] == part_colour["p01"].lower()
    assert materials["p02"]["roughness"] == pytest.approx(0.45)
