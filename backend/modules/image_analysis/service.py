"""Run the analysis for one upload and save the result.

Files are written next to the upload and in ``storage/masks``::

    storage/uploads/<id>/analysis.json     the analysis result
    storage/masks/<id>/c01.png             mask of component 1
    storage/masks/<id>/overlay.png         image with the components drawn

The analysis is cached. ``force=True`` runs it again.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from backend.modules.image_analysis.analysis import MAX_COMPONENTS, analyze_image
from backend.modules.image_upload.service import (
    UploadNotFound,
    load_record,
    original_path,
)
from backend.utils.file_manager import storage_dir
from backend.utils.logger import get_logger

logger = get_logger(__name__)

ANALYSIS_NAME = "analysis.json"
OVERLAY_NAME = "overlay.png"
COMPONENT_ID_RE = re.compile(r"^c\d{2,3}$")


class AnalysisNotFound(Exception):
    """The upload has no saved analysis, or the file is gone."""


class AnalysisError(Exception):
    """The image could not be analysed."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _mask_folder(upload_id: str) -> Path:
    """Return ``storage/masks/<id>`` and create it."""
    folder = storage_dir("masks") / upload_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _write_json(path: Path, data: dict) -> None:
    """Write JSON in one step, so a crash never leaves half a file."""
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(path)


def analyze_upload(
    upload_id: str,
    *,
    force: bool = False,
    max_components: int = MAX_COMPONENTS,
) -> dict:
    """Analyse one saved upload and return the result."""
    record = load_record(upload_id)
    original = original_path(record)
    folder = original.parent
    cache = folder / ANALYSIS_NAME

    if cache.is_file() and not force:
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("Ignoring unreadable analysis cache: %s", cache)

    try:
        analysis = analyze_image(original.read_bytes(), max_components=max_components)
    except ValueError as error:
        raise AnalysisError(str(error)) from error

    mask_folder = _mask_folder(upload_id)
    for old in mask_folder.glob("*.png"):
        old.unlink(missing_ok=True)
    for component_id, mask in analysis.masks.items():
        Image.fromarray(mask, mode="L").save(mask_folder / f"{component_id}.png")
    Image.fromarray(analysis.overlay, mode="RGB").save(mask_folder / OVERLAY_NAME)

    result = analysis.result
    result["upload_id"] = upload_id
    result["original_filename"] = record.get("original_filename")
    result["source_sha256"] = record.get("sha256")
    result["analyzed_at"] = _now()
    for component in result["components"]:
        component["mask_url"] = (
            f"/api/uploads/{upload_id}/analysis/masks/{component['id']}"
        )
    result["overlay_url"] = f"/api/uploads/{upload_id}/analysis/overlay"

    _write_json(cache, result)
    logger.info(
        "Analysed upload %s: %d components, %.1f%% foreground, background %s",
        upload_id,
        len(result["components"]),
        float(result["foreground"]["coverage"]) * 100,
        result["background"]["method"],
    )
    return result


def load_analysis(upload_id: str) -> dict:
    """Return the saved analysis of an upload."""
    record = load_record(upload_id)  # 404 when the upload id is unknown
    cache = original_path(record).parent / ANALYSIS_NAME
    if not cache.is_file():
        raise AnalysisNotFound(upload_id)
    try:
        return json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AnalysisNotFound(upload_id) from error


def mask_file(upload_id: str, component_id: str) -> Path:
    """Return the mask PNG of one component."""
    load_analysis(upload_id)
    if not COMPONENT_ID_RE.match(component_id):
        raise AnalysisNotFound(component_id)
    path = _mask_folder(upload_id) / f"{component_id}.png"
    if not path.is_file():
        raise AnalysisNotFound(component_id)
    return path


def overlay_file(upload_id: str) -> Path:
    """Return the overlay PNG of one analysis."""
    load_analysis(upload_id)
    path = _mask_folder(upload_id) / OVERLAY_NAME
    if not path.is_file():
        raise AnalysisNotFound(upload_id)
    return path


__all__ = [
    "AnalysisError",
    "AnalysisNotFound",
    "UploadNotFound",
    "analyze_upload",
    "load_analysis",
    "mask_file",
    "overlay_file",
]
