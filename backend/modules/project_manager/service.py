"""Save and open projects.

A project is one folder on disk. It holds copies of everything the project
needs, so it stays complete even when the temporary upload is gone::

    storage/projects/<32 hex id>/project.json
    storage/projects/<32 hex id>/image.png      copy of the original image
    storage/projects/<32 hex id>/analysis.json  copy of the image analysis
    storage/projects/<32 hex id>/masks/*.png    component masks and overlay
    storage/projects/<32 hex id>/model/model.json
    storage/projects/<32 hex id>/model/parts/p01.npz

``project.json`` also keeps the material edits, the selected part and the
undo history. Opening a project makes new upload and model copies in
``storage`` and returns them, so the editor can show the project at once.

A material project (see ``material.py``) holds the image, the texture maps and
the surface settings instead. ``kind`` in ``project.json`` tells them apart;
files without it are object projects.

A save builds the new folder as ``<id>.<random>.tmp`` and moves the old one to
``<id>.old`` for a moment. A crash in that moment leaves only ``<id>.old``; it
is renamed back the next time the project is listed or read.

No database is used.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from backend.modules.image_analysis.service import (
    ANALYSIS_NAME,
    OVERLAY_NAME,
    AnalysisNotFound,
    load_analysis,
)
from backend.modules.image_upload.service import (
    METADATA_NAME,
    UploadNotFound,
    load_record,
    original_path,
)
from backend.modules.model_builder.service import (
    MODEL_NAME,
    ModelNotFound,
    load_model,
)
from backend.utils.file_manager import storage_dir, unique_name
from backend.utils.logger import get_logger

logger = get_logger(__name__)

PROJECT_NAME = "project.json"
PROJECT_ID_RE = re.compile(r"^[0-9a-f]{32}$")
PART_ID_RE = re.compile(r"^p\d{2}$")
MAX_HISTORY = 200
MAX_NAME = 80


# Held while a project folder is swapped, restored or looked up, so no request
# sees the moment between the two renames of another one.
_swap_lock = threading.RLock()


class ProjectNotFound(Exception):
    """The project id is unknown, or its folder is gone."""


class ProjectError(Exception):
    """The project cannot be saved or opened."""


def _now() -> str:
    # Microseconds keep the saved order right when two saves are close.
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _write_json(path: Path, data: dict) -> None:
    """Write JSON in one step, so a crash never leaves half a file."""
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(path)


def _project_root() -> Path:
    return storage_dir("projects")


def _old_folder(folder: Path) -> Path:
    """Where the present project waits while the new one is put in place."""
    return folder.with_name(f"{folder.name}.old")


def _restore_old(folder: Path) -> None:
    """Rename ``<id>.old`` back when a crash left no ``<id>``. Hold the lock."""
    old = _old_folder(folder)
    if folder.is_dir() or not old.is_dir():
        return
    try:
        _read_project(old)
        old.rename(folder)
    except (ProjectNotFound, OSError):
        logger.warning("Could not restore the project in %s", old.name)
        return
    logger.info("Restored project %s after an unfinished save", folder.name)


def _folder(project_id: str) -> Path:
    """Return a project folder, or raise ``ProjectNotFound``."""
    if not PROJECT_ID_RE.match(project_id or ""):
        raise ProjectNotFound(project_id)
    folder = _project_root() / project_id
    with _swap_lock:
        _restore_old(folder)
        if not folder.is_dir():
            raise ProjectNotFound(project_id)
    return folder


def _saved(project_id: str) -> tuple[Path, dict]:
    """Return a project folder and its ``project.json``, never mid-swap."""
    with _swap_lock:
        folder = _folder(project_id)
        return folder, _read_project(folder)


def _clean_name(name: str) -> str:
    """Keep the project name short and free of control characters."""
    text = " ".join(str(name or "").split())
    if not text:
        raise ProjectError("The project needs a name.")
    return text[:MAX_NAME]


def _read_project(folder: Path) -> dict:
    path = folder / PROJECT_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:  # ValueError: bad JSON or bad bytes
        raise ProjectNotFound(folder.name) from error
    if not isinstance(data, dict):
        raise ProjectNotFound(folder.name)
    return data


def _kind(data: dict) -> str:
    return data.get("kind", "object")


def _dict(value: object) -> dict:
    """A part of ``project.json`` as a dict. A damaged one counts as empty."""
    return value if isinstance(value, dict) else {}


def _summary(folder: Path, data: dict) -> dict:
    """Return the short facts that the Open dialog needs."""
    statistics = _dict(_dict(data.get("model")).get("statistics"))
    summary = {
        "id": data.get("id", folder.name),
        "kind": _kind(data),
        "name": data.get("name", "Untitled Project"),
        "created_at": data.get("created_at"),
        "updated_at": data.get("updated_at"),
        "original_filename": _dict(data.get("image")).get("original_filename"),
        "components": _dict(data.get("analysis")).get("components", 0),
        "parts": statistics.get("parts", 0),
        "triangles": statistics.get("triangles", 0),
        "image_url": f"/api/projects/{data.get('id', folder.name)}/image",
    }
    if summary["kind"] == "material":
        summary["preset"] = _dict(data.get("settings")).get("preset")
    return summary


def _materials(model: dict, values: dict) -> dict[str, dict]:
    """Keep only known parts with valid material values."""
    known = {part["id"] for part in model.get("parts", [])}
    result: dict[str, dict] = {}
    for part_id, material in (values or {}).items():
        if part_id not in known:
            continue
        result[part_id] = {
            "colour": str(material["colour"]).lower(),
            "roughness": min(1.0, max(0.0, float(material["roughness"]))),
            "metalness": min(1.0, max(0.0, float(material["metalness"]))),
        }
    return result


def _history(model: dict, entries: list, index: int) -> tuple[list[dict], int]:
    """Keep the history entries that still point at a known part."""
    known = {part["id"] for part in model.get("parts", [])}
    kept: list[dict] = []
    for entry in (entries or [])[-MAX_HISTORY:]:
        part_id = entry.get("partId")
        if part_id not in known:
            continue
        kept.append(
            {
                "label": str(entry.get("label", "Material edit"))[:60],
                "partId": part_id,
                "before": entry.get("before"),
                "after": entry.get("after"),
            }
        )
    limit = len(kept) - 1
    return kept, max(-1, min(int(index), limit))


def _copy_image(folder: Path, record: dict) -> dict:
    """Copy the original image into a project folder. Return its facts."""
    original = original_path(record)
    stored_name = Path(str(record.get("stored_name", "original.png"))).name
    image_name = f"image{Path(stored_name).suffix or '.png'}"
    shutil.copyfile(original, folder / image_name)
    image = {
        key: value
        for key, value in record.items()
        if key not in {"id", "file_url", "stored_name"}
    }
    return {**image, "stored_name": stored_name, "path": image_name}


def _copy_project_files(
    folder: Path,
    *,
    record: dict,
    analysis: dict,
    model: dict,
    upload_id: str,
    model_id: str,
) -> dict:
    """Copy the image, the analysis and the model into the project folder."""
    original = original_path(record)
    image = _copy_image(folder, record)

    (folder / "masks").mkdir(parents=True, exist_ok=True)
    mask_folder = storage_dir("masks") / upload_id
    for png in mask_folder.glob("*.png"):
        shutil.copyfile(png, folder / "masks" / png.name)

    analysis_name = ANALYSIS_NAME if (original.parent / ANALYSIS_NAME).is_file() else None
    if analysis_name:
        shutil.copyfile(original.parent / ANALYSIS_NAME, folder / "analysis.json")
    else:
        (folder / "analysis.json").write_text(
            json.dumps(analysis, indent=2), encoding="utf-8"
        )

    model_folder = storage_dir("generated_models") / model_id
    (folder / "model" / "parts").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(model_folder / MODEL_NAME, folder / "model" / MODEL_NAME)
    for npz in (model_folder / "parts").glob("*.npz"):
        shutil.copyfile(npz, folder / "model" / "parts" / npz.name)

    return {
        "image": image,
        "analysis": {
            "path": "analysis.json",
            "components": len(analysis.get("components", [])),
        },
        "model": {
            "id": model_id,
            "path": f"model/{MODEL_NAME}",
            "depth": model.get("depth"),
            "resolution": model.get("resolution"),
            "statistics": model.get("statistics", {}),
        },
    }


def save_project(
    *,
    name: str,
    upload_id: str,
    model_id: str,
    materials: dict | None = None,
    selected_part: str | None = None,
    history: list | None = None,
    history_index: int = -1,
    project_id: str | None = None,
) -> dict:
    """Write a project to disk. A new name is made, or the old one is replaced."""
    try:
        record = load_record(upload_id)
        model = load_model(model_id)
        analysis = load_analysis(upload_id)
    except (UploadNotFound, ModelNotFound) as error:
        raise ProjectError("The image or the model is gone. Build the model again.") from error
    except AnalysisNotFound as error:
        raise ProjectError("Analyze the image before you save the project.") from error

    if model.get("upload_id") != upload_id:
        raise ProjectError("The model does not belong to this image.")

    def fill(folder: Path) -> dict:
        files = _copy_project_files(
            folder,
            record=record,
            analysis=analysis,
            model=model,
            upload_id=upload_id,
            model_id=model_id,
        )
        kept_history, kept_index = _history(model, history or [], history_index)
        part_ids = {part["id"] for part in model.get("parts", [])}
        return {
            "kind": "object",
            "source_upload_id": upload_id,
            "source_model_id": model_id,
            **files,
            "materials": _materials(model, materials or {}),
            "selected_part": selected_part if selected_part in part_ids else None,
            "history": kept_history,
            "history_index": kept_index,
        }

    target, data = _write_project(name, project_id, fill)
    logger.info(
        "Saved project %s (%s): %d parts, %d history entries",
        data["id"],
        data["name"],
        data["model"]["statistics"].get("parts", 0),
        len(data["history"]),
    )
    return _summary(target, data)


def _write_project(
    name: str, project_id: str | None, fill: Callable[[Path], dict]
) -> tuple[Path, dict]:
    """Build a project in a new folder, then put it in place of the old one.

    ``fill`` copies the files of one project kind into the folder it gets and
    returns the fields of ``project.json``. The project on disk is untouched
    until the new folder is complete.
    """
    if project_id is None:
        project_id = unique_name()
        created_at = _now()
    else:
        _, existing = _saved(project_id)
        created_at = existing.get("created_at") or _now()

    target = _project_root() / project_id
    # A name of its own, so two saves of one project do not mix their files.
    temporary = _project_root() / f"{project_id}.{unique_name()}.tmp"
    temporary.mkdir(parents=True)

    try:
        fields = fill(temporary)
        data = {
            "id": project_id,
            "name": _clean_name(name),
            "version": 1,
            "created_at": created_at,
            "updated_at": _now(),
            **fields,
        }
        _write_json(temporary / PROJECT_NAME, data)
        _swap_folder(temporary, target)
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise

    return target, data


def _swap_folder(new: Path, target: Path) -> None:
    """Rename ``new`` to ``target``. The old target survives a failed rename."""
    old = _old_folder(target)
    with _swap_lock:
        try:
            if target.is_dir():
                if old.is_dir():
                    shutil.rmtree(old)
                target.rename(old)
            try:
                new.rename(target)
            except OSError:
                if old.is_dir():
                    old.rename(target)
                raise
        except PermissionError as error:  # a file in the folder is held open
            raise ProjectError(
                "The project folder is in use. Close the files and try again."
            ) from error
        shutil.rmtree(old, ignore_errors=True)


def load_project(project_id: str) -> dict:
    """Return the saved JSON of one project."""
    return _saved(project_id)[1]


def list_projects(limit: int = 50) -> list[dict]:
    """Return the newest projects first."""
    items: list[dict] = []
    root = _project_root()
    # Under the lock: a swap cannot hide a project, and reading does not block it.
    with _swap_lock:
        for name in {path.name.removesuffix(".old") for path in root.iterdir()}:
            if not PROJECT_ID_RE.match(name):
                continue
            folder = root / name
            _restore_old(folder)
            if not folder.is_dir():
                continue
            try:
                items.append(_summary(folder, _read_project(folder)))
            except ProjectNotFound:
                continue
    items.sort(key=lambda item: str(item.get("updated_at") or ""), reverse=True)
    return items[: max(1, limit)]


def project_image(project_id: str) -> tuple[Path, str]:
    """Return the saved project image and its MIME type."""
    folder, data = _saved(project_id)
    image = _dict(data.get("image"))
    path = folder / str(image.get("path", "image.png"))
    if not path.is_file():
        raise ProjectNotFound(project_id)
    return path, str(image.get("mime_type") or "image/png")


@contextmanager
def _new_copies() -> Iterator[list[Path]]:
    """Collect the folders an open makes. Remove them all when it fails."""
    folders: list[Path] = []
    try:
        yield folders
    except Exception:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
        raise


def _restore_upload(folder: Path, data: dict, made: list[Path]) -> dict:
    """Make a new upload from the project image. Return its record."""
    image = data.get("image")
    if not isinstance(image, dict):
        raise ProjectError("The saved project is damaged.")

    source_image = folder / str(image.get("path", "image.png"))
    if not source_image.is_file():
        raise ProjectNotFound(folder.name)
    stored_name = Path(str(image.get("stored_name", "original.png"))).name
    if not stored_name:
        stored_name = "original.png"

    upload_id = unique_name()
    upload_folder = storage_dir("uploads") / upload_id
    upload_folder.mkdir(parents=True, exist_ok=False)
    made.append(upload_folder)
    shutil.copyfile(source_image, upload_folder / stored_name)
    record = {key: value for key, value in image.items() if key != "path"}
    record["id"] = upload_id
    record["stored_name"] = stored_name
    record["file_url"] = f"/api/uploads/{upload_id}/file"
    _write_json(upload_folder / METADATA_NAME, record)
    return record


def open_project(project_id: str) -> dict:
    """Copy a saved project into storage and return everything the editor needs."""
    # Imported here because material.py imports the helpers of this module.
    from backend.modules.project_manager.material import open_material

    folder, data = _saved(project_id)
    opener = open_material if _kind(data) == "material" else _open_object
    with _new_copies() as made:
        return opener(folder, data, made)


def _open_object(folder: Path, data: dict, made: list[Path]) -> dict:
    """Copy the image, analysis, masks and model of an object project."""
    record = _restore_upload(folder, data, made)
    upload_id = record["id"]
    upload_folder = storage_dir("uploads") / upload_id

    try:
        analysis = json.loads(
            (folder / str(data.get("analysis", {}).get("path", "analysis.json"))).read_text(
                encoding="utf-8"
            )
        )
    except (OSError, json.JSONDecodeError) as error:
        raise ProjectError("The saved image analysis is missing.") from error

    analysis["upload_id"] = upload_id
    analysis["original_filename"] = record.get("original_filename")
    for component in analysis.get("components", []):
        component["mask_url"] = (
            f"/api/uploads/{upload_id}/analysis/masks/{component['id']}"
        )
    analysis["overlay_url"] = f"/api/uploads/{upload_id}/analysis/overlay"
    _write_json(upload_folder / ANALYSIS_NAME, analysis)

    mask_target = storage_dir("masks") / upload_id
    mask_target.mkdir(parents=True, exist_ok=True)
    made.append(mask_target)
    for png in (folder / "masks").glob("*.png"):
        shutil.copyfile(png, mask_target / png.name)
    if not (mask_target / OVERLAY_NAME).is_file():
        raise ProjectError("The saved masks are missing.")

    model_id = unique_name()
    try:
        model = json.loads(
            (folder / str(data.get("model", {}).get("path", f"model/{MODEL_NAME}"))).read_text(
                encoding="utf-8"
            )
        )
    except (OSError, json.JSONDecodeError) as error:
        raise ProjectError("The saved model is missing.") from error

    model["id"] = model_id
    model["upload_id"] = upload_id
    for part in model.get("parts", []):
        part["geometry_url"] = f"/api/models/{model_id}/parts/{part['id']}"

    model_folder = storage_dir("generated_models") / model_id
    (model_folder / "parts").mkdir(parents=True, exist_ok=True)
    made.append(model_folder)
    for npz in (folder / "model" / "parts").glob("*.npz"):
        shutil.copyfile(npz, model_folder / "parts" / npz.name)
    _write_json(model_folder / MODEL_NAME, model)

    logger.info(
        "Opened project %s (%s) as upload %s and model %s",
        folder.name,
        data.get("name"),
        upload_id,
        model_id,
    )
    return {
        "kind": "object",
        "project": _summary(folder, data),
        "upload": record,
        "analysis": analysis,
        "model": model,
        "state": {
            "materials": data.get("materials", {}),
            "selected_part": data.get("selected_part"),
            "history": data.get("history", []),
            "history_index": data.get("history_index", -1),
        },
    }


__all__ = [
    "ProjectError",
    "ProjectNotFound",
    "PART_ID_RE",
    "list_projects",
    "load_project",
    "open_project",
    "project_image",
    "save_project",
]
