"""Material mode tests: colours, texture maps, settings and the material API."""

from __future__ import annotations

import io
import itertools
import threading

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pydantic import ValidationError

from backend.main import app
from backend.modules.image_analysis.preprocess import open_image
from backend.modules.material_maker import service
from backend.modules.material_maker.maps import (
    extract_maps,
    normal_from_height,
    scale_normal_map,
)
from backend.modules.material_maker.settings import PRESETS, SurfaceSettings
from backend.utils import file_manager

FLAT_NORMAL = (128, 128, 255)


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


def tile_image() -> tuple[bytes, np.ndarray]:
    """Light tiles with dark grout lines. Also returns the grout mask."""
    image = Image.new("RGB", (240, 240), (220, 215, 205))
    draw = ImageDraw.Draw(image)
    for position in range(0, 240, 60):
        draw.rectangle((position, 0, position + 4, 239), fill=(60, 55, 50))
        draw.rectangle((0, position, 239, position + 4), fill=(60, 55, 50))
    grout = np.asarray(image)[:, :, 0] < 100
    return png(image), grout


def two_colour_image() -> bytes:
    """70 percent brown, 30 percent blue."""
    image = Image.new("RGB", (100, 100), (150, 90, 40))
    ImageDraw.Draw(image).rectangle((70, 0, 99, 99), fill=(30, 60, 200))
    return png(image)


def rgb_of(colour: str) -> np.ndarray:
    return np.array([int(colour[start : start + 2], 16) for start in (1, 3, 5)])


def upload(client: TestClient, data: bytes) -> str:
    response = client.post("/api/uploads", files={"file": ("a.png", data, "image/png")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_flat_image_gives_flat_maps() -> None:
    maps = extract_maps(png(Image.new("RGB", (80, 60), (120, 100, 80))))

    assert np.abs(maps.height.astype(int) - 128).max() <= 1
    assert np.abs(maps.normal.astype(int) - FLAT_NORMAL).max() <= 1
    assert np.ptp(maps.roughness) == 0
    assert [item["share"] for item in maps.colours] == [1.0]


def test_tile_grout_is_lower_than_the_tile() -> None:
    data, grout = tile_image()
    height = extract_maps(data).height

    assert height[grout].mean() < height[~grout].mean() - 40


def test_roughness_stays_in_range() -> None:
    roughness = extract_maps(tile_image()[0]).roughness

    assert roughness.min() >= round(0.65 * 255)
    assert np.ptp(roughness) > 0


def test_colours_are_found_and_sorted() -> None:
    colours = extract_maps(two_colour_image()).colours

    assert len(colours) == 2
    assert np.abs(rgb_of(colours[0]["colour"]) - (150, 90, 40)).max() <= 6
    assert np.abs(rgb_of(colours[1]["colour"]) - (30, 60, 200)).max() <= 6
    assert colours[0]["share"] == pytest.approx(0.7, abs=0.03)
    assert colours[1]["share"] == pytest.approx(0.3, abs=0.03)


def test_same_image_gives_same_maps() -> None:
    noise = np.random.default_rng(1).integers(0, 256, (90, 120, 3), dtype=np.uint8)
    data = png(Image.fromarray(noise))
    first, second = extract_maps(data), extract_maps(data)

    for name in ("basecolor", "height", "normal", "roughness"):
        assert getattr(first, name).tobytes() == getattr(second, name).tobytes()
    assert first.colours == second.colours
    assert sum(item["share"] for item in first.colours) == pytest.approx(1.0, abs=0.01)


@pytest.mark.parametrize(
    "size, expected", [((3000, 1500), (1024, 512)), ((40, 30), (40, 30))]
)
def test_maps_are_limited_and_keep_proportions(size, expected) -> None:
    maps = extract_maps(png(Image.new("RGB", size, (90, 90, 90))))
    width, height = expected

    assert maps.basecolor.shape == maps.normal.shape == (height, width, 3)
    assert maps.height.shape == maps.roughness.shape == (height, width)


def test_transparent_pixels_are_put_on_white() -> None:
    maps = extract_maps(png(Image.new("RGBA", (20, 20), (0, 0, 0, 0))))

    assert (maps.basecolor == 255).all()


def test_bad_image_is_rejected() -> None:
    with pytest.raises(ValueError):
        extract_maps(b"not an image")


def test_normal_points_away_from_a_slope() -> None:
    right = np.tile(np.linspace(0, 1, 100), (100, 1))
    up = right.T[::-1]

    assert normal_from_height(right)[:, :, 0].mean() < 128
    assert normal_from_height(up)[:, :, 1].mean() < 128


def test_normal_strength_gives_45_degrees() -> None:
    # A height step of 1.0 over 1 % of the long side (2 of 200 pixels).
    height = np.tile(np.arange(200) * 0.5, (200, 1))
    x, _, z = normal_from_height(height)[100, 100].astype(int) - (128, 128, 128)

    assert -x == pytest.approx(z, abs=2)


def test_scale_normal_map() -> None:
    normal = normal_from_height(np.random.default_rng(2).random((30, 30)) * 0.2)

    assert np.abs(scale_normal_map(normal, 0).astype(int) - FLAT_NORMAL).max() <= 1
    mirrored = scale_normal_map(normal, -1).astype(int)
    original = normal.astype(int)
    assert np.abs(mirrored[:, :, :2] - (256 - original[:, :, :2])).max() <= 1
    assert np.abs(mirrored[:, :, 2] - original[:, :, 2]).max() <= 1


def test_material_api_saves_and_serves_maps(storage, monkeypatch) -> None:
    clock = itertools.count()
    monkeypatch.setattr(service, "_now", lambda: f"time-{next(clock)}")

    with TestClient(app) as client:
        upload_id = upload(client, tile_image()[0])
        url = f"/api/uploads/{upload_id}/material"
        record = client.post(url).json()
        maps = {name: client.get(link) for name, link in record["maps"].items()}
        cached = client.post(url).json()
        saved = client.get(url).json()
        forced = client.post(url, params={"force": "true"}).json()

    assert record["upload_id"] == upload_id
    assert record["version"] == 1
    assert (record["width"], record["height"]) == (240, 240)
    assert record["colours"][0]["colour"].startswith("#")
    assert record["presets"] == PRESETS
    assert record["default_preset"] == "stone"
    assert record["estimated"] is True
    assert record["note"]
    assert set(maps) == {"basecolor", "height", "normal", "roughness"}
    for response in maps.values():
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
    assert cached["created_at"] == saved["created_at"] == record["created_at"]
    assert forced["created_at"] != record["created_at"]
    assert (storage / "textures" / upload_id / "material.json").is_file()
    assert service.load_map(upload_id, "height.png").shape == (240, 240)
    assert service.load_map(upload_id, "normal.png").shape == (240, 240, 3)


def test_material_unknown_ids_and_names_return_404(storage) -> None:
    with TestClient(app) as client:
        for unknown in ("0" * 32, "missing"):
            assert client.post(f"/api/uploads/{unknown}/material").status_code == 404
            assert client.get(f"/api/uploads/{unknown}/material").status_code == 404

        url = f"/api/uploads/{upload(client, tile_image()[0])}/material"
        not_made = client.get(url)
        assert not_made.status_code == 404
        assert not_made.json()["detail"] == "This image has no material yet."
        assert client.get(f"{url}/maps/height.png").status_code == 404

        client.post(url)
        for name in ("evil.png", "..%2Fmaterial.json", "material.json"):
            assert client.get(f"{url}/maps/{name}").status_code == 404


def test_presets_are_full_settings() -> None:
    assert SurfaceSettings().model_dump() == PRESETS["stone"]
    for name, values in PRESETS.items():
        assert SurfaceSettings(**values).preset == name
        assert (values["shape"], values["repeat"], values["invert"]) == ("slab", 1, False)
        assert values["metalness"] == 0.0
    assert {name: (v["roughness"], v["bump"]) for name, v in PRESETS.items()} == {
        "stone": (0.9, 0.5),
        "wood": (0.7, 0.25),
        "tile": (0.35, 0.35),
    }


@pytest.mark.parametrize(
    "values",
    [
        {"bump": 1.1},
        {"roughness": -0.1},
        {"metalness": 2},
        {"repeat": 0},
        {"repeat": 7},
        {"shape": "cone"},
        {"preset": "glass"},
    ],
)
def test_settings_ranges(values) -> None:
    with pytest.raises(ValidationError):
        SurfaceSettings(**values)


def test_16_bit_greyscale_is_scaled_not_clipped() -> None:
    values = np.tile(np.linspace(0, 30000, 200).astype(np.uint16), (50, 1))
    data = png(Image.fromarray(values))

    image = open_image(data)

    assert image.mode == "L"
    assert np.array_equal(np.asarray(image), values >> 8)
    assert extract_maps(data).basecolor.mean() == pytest.approx((values >> 8).mean(), abs=1)


@pytest.mark.parametrize(
    "mode, dtype", [("I;16B", ">u2"), ("I", np.int32)]
)
def test_wide_integer_modes_are_scaled_safely(monkeypatch, mode, dtype) -> None:
    values = [0, 256, 65535] if mode == "I;16B" else [-5, 256, 70000]
    source = Image.frombytes(mode, (3, 1), np.array(values, dtype=dtype).tobytes())
    monkeypatch.setattr(Image, "open", lambda _: source)

    assert np.asarray(open_image(b"")).tolist() == [[0, 1, 255]]


@pytest.mark.parametrize("mode", ["L", "RGB", "RGBA"])
def test_8_bit_images_are_unchanged(mode) -> None:
    channels = len(mode)
    noise = np.random.default_rng(3).integers(0, 256, (12, 16, channels), dtype=np.uint8)
    source = Image.fromarray(noise.squeeze())

    image = open_image(png(source))

    assert image.mode == mode
    assert image.tobytes() == source.tobytes()


@pytest.mark.parametrize("size", [(1, 1), (2, 3)])
def test_tiny_images_give_valid_maps(size) -> None:
    maps = extract_maps(png(Image.new("RGB", size, (120, 100, 80))))
    width, height = size

    assert maps.basecolor.shape == maps.normal.shape == (height, width, 3)
    assert maps.height.shape == maps.roughness.shape == (height, width)
    assert [item["share"] for item in maps.colours] == [1.0]


def test_failed_save_is_rebuilt_on_the_next_post(storage, monkeypatch) -> None:
    with TestClient(app) as client:
        upload_id = upload(client, tile_image()[0])
        url = f"/api/uploads/{upload_id}/material"
        client.post(url)
        folder = storage / "textures" / upload_id
        complete = {name: (folder / name).read_bytes() for name in service.MAP_NAMES}
        real_save = Image.Image.save
        saved = []

        def failing_save(image, target, *args, **kwargs):
            if saved:  # the second map breaks half way
                target.write_bytes(b"half")
                raise OSError("disk full")
            saved.append(target)
            real_save(image, target, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(Image.Image, "save", failing_save)
            with pytest.raises(OSError):
                service.make_material(upload_id, force=True)

        assert client.get(url).status_code == 404
        assert all((folder / name).read_bytes() == complete[name] for name in complete if name != "basecolor.png")
        assert client.post(url).status_code == 200

    assert {name: (folder / name).read_bytes() for name in service.MAP_NAMES} == complete


def test_parallel_requests_make_the_material_once(storage, monkeypatch) -> None:
    calls = []
    real_extract = service.extract_maps

    def counting_extract(data):
        calls.append(data)
        return real_extract(data)

    monkeypatch.setattr(service, "extract_maps", counting_extract)
    with TestClient(app) as client:
        upload_id = upload(client, tile_image()[0])

    records, errors = [], []

    def request() -> None:
        try:
            records.append(service.make_material(upload_id))
        except Exception as error:  # the test reports any error
            errors.append(error)

    threads = [threading.Thread(target=request) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len(calls) == 1
    assert len(records) == 4
    assert all(record == records[0] for record in records)
