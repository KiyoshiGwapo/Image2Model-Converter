"""Save and load generated models.

Each model gets its own folder::

    storage/generated_models/<model id>/model.json
    storage/generated_models/<model id>/parts/p01.npz

The ``.npz`` file holds the vertices, the faces and the normals of one part.
The JSON holds the facts that the editor needs, and the part URLs.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

from backend.modules.image_analysis.service import (
    AnalysisNotFound,
    analyze_upload,
    load_analysis,
)
from backend.modules.image_upload.service import UploadNotFound
from backend.modules.model_builder.builder import (
    DEFAULT_DEPTH_FACTOR,
    DEFAULT_RESOLUTION,
    ModelBuildError,
    PartMesh,
    build_model,
)
from backend.utils.file_manager import storage_dir, unique_name
from backend.utils.logger import get_logger

logger = get_logger(__name__)

MODEL_NAME = "model.json"
MODEL_ID_RE = re.compile(r"^[0-9a-f]{32}$")
PART_ID_RE = re.compile(r"^p\d{2}$")


class ModelNotFound(Exception):
    """The model id is unknown, or its files are gone."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _model_folder(model_id: str) -> Path:
    """Return the folder of a model, and check its id first."""
    if not MODEL_ID_RE.match(model_id or ""):
        raise ModelNotFound(model_id)
    folder = storage_dir("generated_models") / model_id
    if not folder.is_dir():
        raise ModelNotFound(model_id)
    return folder


def _write_json(path: Path, data: dict) -> None:
    """Write JSON in one step, so a crash never leaves half a file."""
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(path)


def _load_masks(upload_id: str, analysis: dict) -> dict[str, np.ndarray]:
    """Read the saved mask PNG of every component of the analysis."""
    folder = storage_dir("masks") / upload_id
    masks: dict[str, np.ndarray] = {}
    for component in analysis.get("components", []):
        path = folder / f"{component['id']}.png"
        if not path.is_file():
            continue
        with Image.open(path) as image:
            masks[str(component["id"])] = np.asarray(image.convert("L"), dtype=np.uint8)
    return masks


def _save_part(folder: Path, index: int, part: PartMesh) -> dict:
    """Write one part to disk and return its metadata."""
    part_id = f"p{index:02d}"
    np.savez_compressed(
        folder / f"{part_id}.npz",
        vertices=part.vertices.astype(np.float32),
        faces=part.faces.astype(np.int32),
        normals=part.normals.astype(np.float32),
    )
    low = part.vertices.min(axis=0)
    high = part.vertices.max(axis=0)
    return {
        "id": part_id,
        "component_id": part.component_id,
        "name": part.name,
        "colour": part.colour,
        "mean_rgb": part.mean_rgb,
        "vertices": int(part.vertices.shape[0]),
        "triangles": int(part.faces.shape[0]),
        "watertight": part.watertight,
        "bounds": {
            "min": [round(float(value), 4) for value in low],
            "max": [round(float(value), 4) for value in high],
            "size": [
                round(float(high[axis] - low[axis]), 4) for axis in range(3)
            ],
        },
    }


def build_upload_model(
    upload_id: str,
    *,
    depth: float = DEFAULT_DEPTH_FACTOR,
    resolution: int = DEFAULT_RESOLUTION,
) -> dict:
    """Build a model from the saved analysis of one upload. Returns metadata."""
    try:
        analysis = load_analysis(upload_id)
    except AnalysisNotFound:
        # The user can build a model before opening the analysis: do it now.
        analysis = analyze_upload(upload_id)

    masks = _load_masks(upload_id, analysis)
    try:
        parts, bounds = build_model(
            analysis, masks, depth_factor=depth, resolution=resolution
        )
    except ModelBuildError as error:
        raise ModelBuildError(str(error)) from error

    model_id = unique_name()
    folder = storage_dir("generated_models") / model_id
    parts_folder = folder / "parts"
    parts_folder.mkdir(parents=True, exist_ok=True)

    part_records = []
    for index, part in enumerate(parts, start=1):
        record = _save_part(parts_folder, index, part)
        record["geometry_url"] = f"/api/models/{model_id}/parts/{record['id']}"
        part_records.append(record)

    metadata = {
        "id": model_id,
        "upload_id": upload_id,
        "source_sha256": analysis.get("source_sha256"),
        "created_at": _now(),
        "version": 1,
        "units": "relative",
        "estimated": True,
        "depth": round(float(depth), 3),
        "resolution": int(resolution),
        "bounds": bounds,
        "statistics": {
            "parts": len(part_records),
            "vertices": sum(part["vertices"] for part in part_records),
            "triangles": sum(part["triangles"] for part in part_records),
            "watertight_parts": sum(1 for part in part_records if part["watertight"]),
        },
        "parts": part_records,
        "note": (
            "Estimated from one view. Hidden sides are not real, and sizes are "
            "relative, not measured."
        ),
    }
    _write_json(folder / MODEL_NAME, metadata)
    logger.info(
        "Built model %s for upload %s: %d parts, %d triangles",
        model_id,
        upload_id,
        metadata["statistics"]["parts"],
        metadata["statistics"]["triangles"],
    )
    return metadata


def load_model(model_id: str) -> dict:
    """Return the metadata of one model."""
    path = _model_folder(model_id) / MODEL_NAME
    if not path.is_file():
        raise ModelNotFound(model_id)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ModelNotFound(model_id) from error


def part_geometry(model_id: str, part_id: str) -> dict:
    """Return the vertices, faces and normals of one part."""
    metadata = load_model(model_id)
    if not PART_ID_RE.match(part_id):
        raise ModelNotFound(part_id)
    if part_id not in {part["id"] for part in metadata["parts"]}:
        raise ModelNotFound(part_id)

    path = _model_folder(model_id) / "parts" / f"{part_id}.npz"
    if not path.is_file():
        raise ModelNotFound(part_id)
    try:
        with np.load(path, allow_pickle=False) as data:
            vertices = np.round(data["vertices"].ravel(), 4)
            faces = data["faces"].ravel()
            normals = np.round(data["normals"].ravel(), 3)
    except (OSError, ValueError, KeyError) as error:
        raise ModelNotFound(part_id) from error

    return {
        "model_id": model_id,
        "part_id": part_id,
        "vertices": vertices.tolist(),
        "indices": faces.tolist(),
        "normals": normals.tolist(),
    }


def latest_model(upload_id: str) -> dict | None:
    """Return the newest model of one upload, or ``None``."""
    root = storage_dir("generated_models")
    newest: dict | None = None
    for folder in root.iterdir():
        if not folder.is_dir() or not MODEL_ID_RE.match(folder.name):
            continue
        try:
            metadata = load_model(folder.name)
        except ModelNotFound:
            continue
        if metadata.get("upload_id") != upload_id:
            continue
        if newest is None or metadata.get("created_at", "") > newest.get("created_at", ""):
            newest = metadata
    return newest


__all__ = [
    "AnalysisNotFound",
    "ModelBuildError",
    "ModelNotFound",
    "UploadNotFound",
    "build_upload_model",
    "latest_model",
    "load_model",
    "part_geometry",
]
