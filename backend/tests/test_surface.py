"""Surface tests: geometry, render and export of a material."""

from __future__ import annotations

import io
import json
import zipfile

import cv2
import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.main import app
from backend.modules.exporter import surface as export_surface_module
from backend.modules.material_maker import service as material_service
from backend.modules.material_maker.geometry import build_surface
from backend.modules.material_maker.maps import extract_maps
from backend.modules.material_maker.settings import SurfaceSettings
from backend.modules.renderer import rasterizer
from backend.modules.renderer.surface import draw_surface
from backend.utils import file_manager

SHAPES = ("slab", "sphere", "cube")
EXPORT_FILES = (
    "model.glb",
    "model.gltf",
    "model.obj",
    "model.mtl",
    "model.stl",
    "basecolor.png",
    "normal.png",
    "roughness.png",
    "height.png",
    "model.zip",
)


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Send all files of a test to a temporary storage folder."""
    root = tmp_path / "storage"
    (root / "uploads").mkdir(parents=True)
    monkeypatch.setattr(file_manager, "STORAGE_DIR", root)
    return root


def png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def quadrants() -> bytes:
    """Red top-left, green top-right, blue bottom-left, grey bottom-right."""
    image = Image.new("RGB", (120, 80), (128, 128, 128))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 59, 39), fill=(220, 30, 30))
    draw.rectangle((60, 0, 119, 39), fill=(30, 200, 30))
    draw.rectangle((0, 40, 59, 79), fill=(30, 30, 220))
    return png(image)


def red_blue() -> bytes:
    image = Image.new("RGB", (120, 80), (220, 30, 30))
    ImageDraw.Draw(image).rectangle((60, 0, 119, 79), fill=(30, 30, 220))
    return png(image)


def raised_square() -> bytes:
    """A light square on a darker ground: the square is higher."""
    image = Image.new("RGB", (200, 200), (90, 90, 90))
    ImageDraw.Draw(image).rectangle((60, 60, 139, 139), fill=(170, 170, 170))
    return png(image)


def draw(data: bytes, *, view: str = "front", size=(320, 240), **values) -> np.ndarray:
    maps = extract_maps(data)
    settings = SurfaceSettings(**values)
    surface = build_surface(
        settings.shape,
        maps.height,
        bump=settings.bump,
        repeat=settings.repeat,
        invert=settings.invert,
    )
    return draw_surface(
        surface,
        maps.basecolor,
        maps.normal,
        maps.roughness,
        settings,
        width=size[0],
        height=size[1],
        view=view,
    )


def empty(width: int, height: int) -> np.ndarray:
    """What the renderer draws where there is no surface."""
    none = {"vertices": np.zeros((3, 3)), "faces": np.zeros((0, 3)), "normals": np.zeros((3, 3))}
    return rasterizer.render([none], width=width, height=height)


def covered(pixels: np.ndarray) -> np.ndarray:
    back = empty(pixels.shape[1], pixels.shape[0]).astype(int)
    return (np.abs(pixels.astype(int) - back).max(axis=2) > 6).astype(np.uint8)


def bounds(pixels: np.ndarray) -> tuple[int, int, int, int]:
    rows, columns = np.nonzero(covered(pixels))
    return columns.min(), rows.min(), columns.max(), rows.max()


def upload(client: TestClient, data: bytes) -> str:
    response = client.post("/api/uploads", files={"file": ("a.png", data, "image/png")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def export(client: TestClient, data: bytes, **settings) -> tuple[str, dict]:
    upload_id = upload(client, data)
    response = client.post(f"/api/uploads/{upload_id}/surface/export", json=settings)
    assert response.status_code == 201, response.text
    return upload_id, response.json()


@pytest.mark.parametrize("shape", SHAPES)
def test_geometry_matches_the_contract(storage, shape) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, quadrants())
        # The material is not made yet: the request makes it.
        response = client.get(f"/api/uploads/{upload_id}/surface?shape={shape}&repeat=2")

    assert response.status_code == 200, response.text
    data = response.json()
    assert set(data) == {"shape", "vertices", "normals", "uvs", "indices", "size", "statistics"}
    assert data["shape"] == shape
    count = data["statistics"]["vertices"]
    assert len(data["vertices"]) == len(data["normals"]) == count * 3
    assert len(data["uvs"]) == count * 2
    assert len(data["indices"]) == data["statistics"]["triangles"] * 3
    assert max(data["indices"]) == count - 1
    assert len(data["size"]) == 3 and min(data["size"]) > 0
    assert (storage / "textures" / upload_id / "material.json").is_file()


@pytest.mark.parametrize("query", ["shape=cone", "repeat=7", "repeat=0", "bump=1.1"])
def test_geometry_rejects_bad_settings(storage, query) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, quadrants())
        assert client.get(f"/api/uploads/{upload_id}/surface?{query}").status_code == 422


def test_unknown_upload_and_bad_bodies(storage) -> None:
    with TestClient(app) as client:
        missing = "0" * 32
        assert client.get(f"/api/uploads/{missing}/surface").status_code == 404
        for action in ("render", "export"):
            url = f"/api/uploads/{missing}/surface/{action}"
            assert client.post(url, json={}).status_code == 404
        upload_id = upload(client, quadrants())
        base = f"/api/uploads/{upload_id}/surface"
        assert client.post(f"{base}/export", json={"roughness": 2}).status_code == 422
        assert client.post(f"{base}/render", json={"view": "inside"}).status_code == 422
        assert client.post(f"{base}/render", json={"width": 16}).status_code == 422
        too_large = client.post(f"{base}/render", json={"width": 2560, "height": 2560})
        assert too_large.status_code == 400


def test_render_is_saved_like_an_object_render(storage) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, red_blue())
        response = client.post(
            f"/api/uploads/{upload_id}/surface/render",
            json={"preset": "tile", "width": 320, "height": 240, "view": "front"},
        )
        assert response.status_code == 201, response.text
        record = response.json()
        image = client.get(record["image_url"])
        listed = client.get("/api/renders").json()["renders"]

    assert record["kind"] == "material" and record["model_id"] is None
    assert record["parts"] == 1 and record["upload_id"] == upload_id
    assert record["settings"]["preset"] == "tile"
    assert record["triangles"] > 0 and record["view"] == "front"
    assert listed[0]["id"] == record["id"]
    pixels = np.asarray(Image.open(io.BytesIO(image.content)))
    assert pixels.shape == (240, 320, 3)


def test_render_shows_the_photo_the_right_way_round() -> None:
    pixels = draw(red_blue())
    left, right = pixels[120, 90].astype(int), pixels[120, 230].astype(int)
    assert left[0] > left[2] + 60
    assert right[2] > right[0] + 60
    assert pixels.std() > 20

    pixels = draw(quadrants())
    red, green = pixels[75, 100].astype(int), pixels[75, 220].astype(int)
    blue = pixels[165, 100].astype(int)
    assert red.argmax() == 0 and green.argmax() == 1 and blue.argmax() == 2


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("view", list(rasterizer.VIEWS))
def test_no_holes_in_any_view(shape, view) -> None:
    image = Image.new("RGB", (120, 80), (200, 180, 150))
    pixels = draw(png(image), view=view, shape=shape, bump=0.0, repeat=2)

    mask = covered(pixels)
    hull = cv2.convexHull(np.column_stack(np.nonzero(mask)[::-1]).astype(np.int32))
    full = cv2.fillConvexPoly(np.zeros_like(mask), hull, 1)
    assert mask.sum() > 1000
    assert mask.sum() / full.sum() > 0.98


def test_bumps_are_lit_from_above_left_and_invert_swaps_it() -> None:
    def edges(invert: bool) -> tuple[float, float]:
        pixels = draw(raised_square(), bump=1.0, invert=invert, size=(400, 400))
        grey = pixels.astype(float).mean(axis=2)
        x0, y0, x1, y1 = bounds(pixels)

        def patch(u: float, v: float) -> float:
            x, y = int(x0 + u * (x1 - x0)), int(y0 + v * (y1 - y0))
            return grey[y - 1 : y + 2, x - 1 : x + 2].mean()

        # Just outside against just inside the step, on the top and bottom.
        return patch(0.5, 0.295), patch(0.5, 0.705)

    top, bottom = edges(False)
    assert top > bottom + 15
    top, bottom = edges(True)
    assert bottom > top + 15


def test_rougher_settings_have_a_lower_highlight() -> None:
    data = png(Image.new("RGB", (64, 64), (100, 100, 100)))
    smooth = draw(data, shape="sphere", roughness=0.1)
    rough = draw(data, shape="sphere", roughness=1.0)
    assert int(smooth.max()) > int(rough.max()) + 20


def test_export_writes_every_file(storage) -> None:
    with TestClient(app) as client:
        upload_id, record = export(client, quadrants(), preset="tile", metalness=0.2)
        downloads = {item["name"]: client.get(item["download_url"]) for item in record["files"]}
        outside = client.get(f"/api/exports/{record['id']}/files/../export.json")
        encoded = client.get(f"/api/exports/{record['id']}/files/..%2Fexport.json")
        other = client.get(f"/api/exports/{record['id']}/files/other.png")
        listed = client.get("/api/exports").json()["exports"]

    assert tuple(downloads) == EXPORT_FILES
    assert all(response.status_code == 200 for response in downloads.values())
    assert outside.status_code == encoded.status_code == other.status_code == 404
    assert downloads["basecolor.png"].headers["content-type"] == "image/png"
    assert downloads["model.zip"].headers["content-type"] == "application/zip"
    assert record["formats"] == ["glb", "gltf", "obj", "mtl", "stl", "png", "zip"]
    assert record["kind"] == "material" and record["model_id"] is None
    assert record["parts"] == 1 and record["upload_id"] == upload_id
    assert record["triangles"] > 0
    assert record["settings"]["metalness"] == 0.2
    assert listed[0]["id"] == record["id"]


def test_export_failing_at_the_record_leaves_no_folder(storage, monkeypatch) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, quadrants())
    material_service.make_material(upload_id)

    def failing_write(path, data) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(export_surface_module, "_write_json", failing_write)
    with pytest.raises(OSError):
        export_surface_module.export_surface(upload_id, SurfaceSettings())

    exports = storage / "exports"
    assert not exports.exists() or list(exports.iterdir()) == []


def test_glb_has_textures_normals_and_the_photo_the_right_way_up(storage) -> None:
    with TestClient(app) as client:
        _, record = export(client, quadrants(), roughness=0.4, metalness=0.3)
    folder = storage / "exports" / record["id"]

    scene = trimesh.load(folder / "model.glb")
    mesh = next(iter(scene.geometry.values()))
    material = mesh.visual.material
    uvs = np.asarray(mesh.visual.uv)
    assert uvs.min() >= 0.0 and uvs.max() <= 1.0
    assert material.normalTexture is not None
    assert material.roughnessFactor == pytest.approx(0.4)
    assert material.metallicFactor == pytest.approx(0.3)
    packed = np.asarray(material.metallicRoughnessTexture.convert("RGB"))
    roughness = np.asarray(Image.open(folder / "roughness.png"))
    assert np.array_equal(packed[:, :, 1], roughness)
    assert (packed[:, :, 2] == 255).all()

    vertices = np.asarray(mesh.vertices)
    front = vertices[:, 2] > 0.2
    corner = np.where(front, vertices[:, 1] - vertices[:, 0], -np.inf).argmax()
    base = material.baseColorTexture.convert("RGB")
    u, v = uvs[corner]
    colour = base.getpixel(
        (int(np.clip(u * base.width, 1, base.width - 2)),
         int(np.clip((1 - v) * base.height, 1, base.height - 2)))
    )
    assert colour == (220, 30, 30)

    gltf = json.loads((folder / "model.gltf").read_text(encoding="utf-8"))
    assert "NORMAL" in gltf["meshes"][0]["primitives"][0]["attributes"]
    assert all(buffer["uri"].startswith("data:") for buffer in gltf["buffers"])
    assert len(gltf["images"]) == 3


def test_obj_mtl_and_zip_belong_together(storage) -> None:
    with TestClient(app) as client:
        _, record = export(client, quadrants(), shape="cube", roughness=0.4, metalness=0.3)
    folder = storage / "exports" / record["id"]

    with zipfile.ZipFile(folder / "model.zip") as archive:
        names = archive.namelist()
        mtl = archive.read("model.mtl").decode("utf-8")
        obj = archive.read("model.obj").decode("utf-8")
    assert sorted(names) == sorted(name for name in EXPORT_FILES if name != "model.zip")

    lines = dict(line.split(" ", 1) for line in mtl.splitlines() if " " in line)
    assert lines["map_Kd"] == "basecolor.png"
    assert lines["norm"] == "normal.png"
    assert lines["map_Pr"] == "roughness.png"
    assert all(lines[key] in names for key in ("map_Kd", "norm", "map_Pr"))
    assert float(lines["Pr"]) == pytest.approx(0.4)
    assert float(lines["Pm"]) == pytest.approx(0.3)

    rows = obj.splitlines()
    assert "mtllib model.mtl" in rows and f"usemtl {lines['newmtl']}" in rows
    count = sum(row.startswith("v ") for row in rows)
    assert count == sum(row.startswith("vt ") for row in rows)
    assert count == sum(row.startswith("vn ") for row in rows)
    faces = [row.split()[1:] for row in rows if row.startswith("f ")]
    assert len(faces) == record["triangles"]
    assert all(len(set(corner.split("/"))) == 1 for corner in faces[0])
    loaded = trimesh.load(folder / "model.obj", force="mesh")
    assert len(loaded.faces) == record["triangles"]


def test_maps_follow_bump_and_invert_and_stl_is_closed(storage) -> None:
    with TestClient(app) as client:
        upload_id, plain = export(client, raised_square(), bump=1.0)
        url = f"/api/uploads/{upload_id}/surface/export"
        inverted = client.post(url, json={"bump": 1.0, "invert": True}).json()
        flat = client.post(url, json={"bump": 0.0}).json()

    def read(record: dict, name: str) -> np.ndarray:
        path = storage / "exports" / record["id"] / name
        return np.asarray(Image.open(path)).astype(int)

    assert np.array_equal(read(inverted, "height.png"), 255 - read(plain, "height.png"))
    assert np.abs(read(flat, "normal.png") - (128, 128, 255)).max() <= 1
    mirrored = read(plain, "normal.png")[:, :, :2] + read(inverted, "normal.png")[:, :, :2]
    assert np.abs(mirrored - 256).max() <= 2

    stl = trimesh.load(storage / "exports" / plain["id"] / "model.stl")
    stl.merge_vertices()
    assert stl.is_watertight and stl.volume > 0
    front = stl.vertices[stl.vertices[:, 2] > 0.1, 2]
    assert np.ptp(front) > 0.05
