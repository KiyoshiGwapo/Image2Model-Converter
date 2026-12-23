"""Save and open material projects.

The folder of a material project::

    storage/projects/<32 hex id>/project.json
    storage/projects/<32 hex id>/image.png               copy of the original image
    storage/projects/<32 hex id>/textures/material.json  copy of the material record
    storage/projects/<32 hex id>/textures/*.png          copy of the texture maps

Opening copies the maps as they are. They are not made again.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from backend.modules.image_upload.service import UploadNotFound, load_record
from backend.modules.material_maker.service import (
    MAP_NAMES,
    MATERIAL_NAME,
    MaterialError,
    make_material,
    map_file,
    material_urls,
)
from backend.modules.material_maker.settings import SurfaceSettings
from backend.modules.project_manager.service import (
    ProjectError,
    _copy_image,
    _restore_upload,
    _summary,
    _write_json,
    _write_project,
)
from backend.utils.file_manager import storage_dir
from backend.utils.logger import get_logger

logger = get_logger(__name__)

TEXTURES = "textures"


def save_material_project(
    *,
    name: str,
    upload_id: str,
    settings: dict,
    project_id: str | None = None,
) -> dict:
    """Write a material project to disk. The material is made when needed."""
    try:
        record = load_record(upload_id)
        material = make_material(upload_id)
    except UploadNotFound as error:
        raise ProjectError("The image is gone. Upload it again.") from error
    except MaterialError as error:
        raise ProjectError(str(error)) from error

    def fill(folder: Path) -> dict:
        image = _copy_image(folder, record)
        (folder / TEXTURES).mkdir()
        for map_name in MAP_NAMES:
            shutil.copyfile(map_file(upload_id, map_name), folder / TEXTURES / map_name)
        _write_json(folder / TEXTURES / MATERIAL_NAME, material)
        return {
            "kind": "material",
            "source_upload_id": upload_id,
            "image": image,
            "material": {"path": f"{TEXTURES}/{MATERIAL_NAME}"},
            "settings": SurfaceSettings(**settings).model_dump(),
        }

    target, data = _write_project(name, project_id, fill)
    logger.info("Saved material project %s (%s)", data["id"], data["name"])
    return _summary(target, data)


def open_material(folder: Path, data: dict, made: list[Path]) -> dict:
    """Copy the image and the maps of a material project into storage.

    Every new folder is added to ``made``, so the caller can remove it when a
    later step fails.
    """
    source = folder / TEXTURES
    try:
        material = json.loads((source / MATERIAL_NAME).read_text(encoding="utf-8"))
        settings = SurfaceSettings.model_validate(data.get("settings", {})).model_dump()
    except (OSError, ValueError) as error:  # ValueError: bad JSON or bad settings
        raise ProjectError("The saved material is missing or damaged.") from error
    if not isinstance(material, dict):
        raise ProjectError("The saved material is damaged.")
    if not all((source / name).is_file() for name in MAP_NAMES):
        raise ProjectError("The saved texture maps are missing.")

    record = _restore_upload(folder, data, made)
    upload_id = record["id"]
    target = storage_dir(TEXTURES) / upload_id
    target.mkdir(parents=True, exist_ok=False)
    made.append(target)
    for name in MAP_NAMES:
        shutil.copyfile(source / name, target / name)
    material["upload_id"] = upload_id
    material["maps"] = material_urls(upload_id)
    _write_json(target / MATERIAL_NAME, material)

    logger.info(
        "Opened material project %s (%s) as upload %s",
        folder.name,
        data.get("name"),
        upload_id,
    )
    return {
        "kind": "material",
        "project": _summary(folder, data),
        "upload": record,
        "material": material,
        "settings": settings,
    }
