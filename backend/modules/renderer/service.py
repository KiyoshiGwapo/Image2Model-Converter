"""Save and open rendered PNG images.

Every render gets its own folder::

    storage/renders/<32 hex id>/render.png
    storage/renders/<32 hex id>/render.json

The JSON keeps the model id, the image size, the view and the material values
that made the image, so the render stays readable after the model is gone.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

from backend.modules.model_builder.service import (
    ModelNotFound,
    load_model,
    part_geometry,
)
from backend.modules.renderer import rasterizer
from backend.utils.file_manager import storage_dir, unique_name
from backend.utils.logger import get_logger

logger = get_logger(__name__)

RENDER_NAME = "render.json"
IMAGE_NAME = "render.png"
RENDER_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MIN_SIZE = 128
MAX_SIZE = 2560
MAX_PIXELS = 4_000_000
DEFAULT_WIDTH = 1600
DEFAULT_HEIGHT = 1200
SUPERSAMPLE = 2

DEFAULT_ROUGHNESS = rasterizer.DEFAULT_ROUGHNESS
DEFAULT_METALNESS = rasterizer.DEFAULT_METALNESS


class RenderNotFound(Exception):
    """The render id is unknown, or its files are gone."""


class RenderError(Exception):
    """The render cannot be made."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _write_json(path: Path, data: dict) -> None:
    """Write JSON in one step, so a crash never leaves half a file."""
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(path)


def _folder(render_id: str) -> Path:
    """Return a render folder, or raise ``RenderNotFound``."""
    if not RENDER_ID_RE.match(render_id or ""):
        raise RenderNotFound(render_id)
    folder = storage_dir("renders") / render_id
    if not folder.is_dir():
        raise RenderNotFound(render_id)
    return folder


def _material(part: dict, values: dict | None) -> dict:
    """One material: the saved edit, or the part defaults."""
    material = values or {}
    colour = str(material.get("colour") or part.get("colour") or "#c8d0dc")
    if not re.match(r"^#[0-9a-fA-F]{6}$", colour):
        colour = "#c8d0dc"
    try:
        roughness = float(material.get("roughness", DEFAULT_ROUGHNESS))
        metalness = float(material.get("metalness", DEFAULT_METALNESS))
    except (TypeError, ValueError):
        roughness, metalness = DEFAULT_ROUGHNESS, DEFAULT_METALNESS
    return {
        "colour": colour.lower(),
        "roughness": min(1.0, max(0.0, roughness)),
        "metalness": min(1.0, max(0.0, metalness)),
    }


def _check_size(width: int, height: int) -> None:
    if width < MIN_SIZE or height < MIN_SIZE or width > MAX_SIZE or height > MAX_SIZE:
        raise RenderError(
            f"Image size must be from {MIN_SIZE} to {MAX_SIZE} pixels on each side."
        )
    if width * height > MAX_PIXELS:
        raise RenderError("Image is too large. Use a smaller size.")


def render_model(
    upload_id: str,
    model_id: str,
    *,
    materials: dict | None = None,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    view: str = "default",
) -> dict:
    """Render one model with its material values and save the PNG."""
    _check_size(int(width), int(height))
    if view not in rasterizer.VIEWS:
        raise RenderError(f"Unknown view: {view}")

    try:
        model = load_model(model_id)
    except ModelNotFound as error:
        raise RenderError("The model is gone. Build the model again.") from error
    if model.get("upload_id") != upload_id:
        raise RenderError("The model does not belong to this image.")

    parts = []
    material_values = materials or {}
    for record in model.get("parts", []):
        try:
            geometry = part_geometry(model_id, record["id"])
        except ModelNotFound as error:
            raise RenderError(f"Part {record['id']} is gone.") from error
        # The API sends flat lists, so make one row per vertex or triangle.
        parts.append(
            {
                "id": record["id"],
                "vertices": np.asarray(geometry["vertices"], dtype=np.float32).reshape(-1, 3),
                "faces": np.asarray(geometry["indices"], dtype=np.int32).reshape(-1, 3),
                "normals": np.asarray(geometry["normals"], dtype=np.float32).reshape(-1, 3),
                "material": _material(record, material_values.get(record["id"])),
            }
        )

    if not parts:
        raise RenderError("The model has no parts to render.")

    started = time.perf_counter()
    pixels = rasterizer.render(
        parts,
        width=int(width),
        height=int(height),
        view=view,
        supersample=SUPERSAMPLE,
    )
    duration_ms = int((time.perf_counter() - started) * 1000)

    render_id = unique_name()
    folder = storage_dir("renders") / render_id
    folder.mkdir(parents=True, exist_ok=False)
    image = Image.fromarray(pixels, mode="RGB")
    image.save(folder / IMAGE_NAME, format="PNG", optimize=True)

    materials_out = {part["id"]: part["material"] for part in parts}
    metadata = {
        "id": render_id,
        "upload_id": upload_id,
        "model_id": model_id,
        "created_at": _now(),
        "width": int(width),
        "height": int(height),
        "view": view,
        "supersample": SUPERSAMPLE,
        "triangles": model.get("statistics", {}).get("triangles", 0),
        "parts": len(parts),
        "materials": materials_out,
        "duration_ms": duration_ms,
        "image_url": f"/api/renders/{render_id}/image",
        "note": (
            "Rendered on the CPU from the model triangles and the material "
            "values. No shadows and no reflections."
        ),
    }
    _write_json(folder / RENDER_NAME, metadata)
    logger.info(
        "Rendered model %s to %s (%dx%d, %s view, %d ms)",
        model_id,
        render_id,
        width,
        height,
        view,
        duration_ms,
    )
    return metadata


def load_render(render_id: str) -> dict:
    """Return the saved facts of one render."""
    path = _folder(render_id) / RENDER_NAME
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RenderNotFound(render_id) from error


def render_image(render_id: str) -> Path:
    """Return the PNG file of one render."""
    path = _folder(render_id) / IMAGE_NAME
    if not path.is_file():
        raise RenderNotFound(render_id)
    return path


def list_renders(limit: int = 50) -> list[dict]:
    """Return the newest renders first, without the material details."""
    items: list[dict] = []
    for folder in storage_dir("renders").iterdir():
        if not folder.is_dir() or not RENDER_ID_RE.match(folder.name):
            continue
        try:
            data = load_render(folder.name)
        except RenderNotFound:
            continue
        data.pop("materials", None)
        items.append(data)
    items.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return items[: max(1, limit)]


__all__ = [
    "DEFAULT_HEIGHT",
    "DEFAULT_WIDTH",
    "MAX_SIZE",
    "MIN_SIZE",
    "RenderError",
    "RenderNotFound",
    "list_renders",
    "load_render",
    "render_image",
    "render_model",
]
