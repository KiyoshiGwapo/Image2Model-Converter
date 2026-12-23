"""Make the material of one upload and save it.

Files are written to ``storage/textures/<id>``::

    material.json    the material record
    basecolor.png    height.png    normal.png    roughness.png

The material is cached. ``force=True`` makes it again.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

from backend.modules.image_upload.service import load_record, original_path
from backend.modules.material_maker.maps import extract_maps
from backend.modules.material_maker.settings import PRESETS
from backend.utils.file_manager import storage_dir
from backend.utils.logger import get_logger

logger = get_logger(__name__)

MATERIAL_NAME = "material.json"
MAP_NAMES = ("basecolor.png", "height.png", "normal.png", "roughness.png")
_NOTE = "Height, normal and roughness are estimated from one photo, not measured."
# One lock for all uploads: a build takes about half a second and there is one user.
_LOCK = threading.Lock()


class MaterialNotFound(Exception):
    """The upload has no saved material, or a file is gone."""


class MaterialError(Exception):
    """The material could not be made from the image."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _folder(upload_id: str) -> Path:
    """Return ``storage/textures/<id>``. Call only with a checked upload id."""
    return storage_dir("textures") / upload_id


def _write_json(path: Path, data: dict) -> None:
    """Write JSON in one step, so a crash never leaves half a file."""
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(path)


def material_urls(upload_id: str) -> dict[str, str]:
    """Return the URL of each map, keyed by the map name without ``.png``."""
    base = f"/api/uploads/{upload_id}/material/maps"
    return {Path(name).stem: f"{base}/{name}" for name in MAP_NAMES}


def load_material(upload_id: str) -> dict:
    """Return the saved material record of an upload."""
    load_record(upload_id)  # checks the id before a path is built
    cache = _folder(upload_id) / MATERIAL_NAME
    try:
        return json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MaterialNotFound(upload_id) from error


def make_material(upload_id: str, *, force: bool = False) -> dict:
    """Return the material of an upload. Make it first when needed."""
    original = original_path(load_record(upload_id))
    folder = _folder(upload_id)

    # The lock makes a second request wait, then use the cache the first one saved.
    with _LOCK:
        if not force and all((folder / name).is_file() for name in MAP_NAMES):
            try:
                return load_material(upload_id)
            except MaterialNotFound:
                logger.warning("Making the material again for upload %s", upload_id)

        try:
            maps = extract_maps(original.read_bytes())
        except ValueError as error:
            raise MaterialError(str(error)) from error

        folder.mkdir(parents=True, exist_ok=True)
        # Without the record a half-finished save is never taken as complete.
        (folder / MATERIAL_NAME).unlink(missing_ok=True)
        for name in MAP_NAMES:
            temporary = folder / f"{name}.tmp"
            Image.fromarray(getattr(maps, Path(name).stem)).save(temporary, format="PNG")
            temporary.replace(folder / name)

        height, width = maps.height.shape
        record = {
            "upload_id": upload_id,
            "version": 1,
            "width": width,
            "height": height,
            "colours": maps.colours,
            "maps": material_urls(upload_id),
            "presets": PRESETS,
            "default_preset": "stone",
            "estimated": True,
            "created_at": _now(),
            "note": _NOTE,
        }
        _write_json(folder / MATERIAL_NAME, record)
    logger.info("Made the material of upload %s (%d x %d)", upload_id, width, height)
    return record


def map_file(upload_id: str, name: str) -> Path:
    """Return the PNG file of one map."""
    load_material(upload_id)
    if name not in MAP_NAMES:
        raise MaterialNotFound(name)
    path = _folder(upload_id) / name
    if not path.is_file():
        raise MaterialNotFound(name)
    return path


def load_map(upload_id: str, name: str) -> np.ndarray:
    """Return one map as a uint8 array."""
    with Image.open(map_file(upload_id, name)) as image:
        return np.array(image)
