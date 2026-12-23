"""Local storage helpers.

The application stores every file in the project ``storage/`` folder. No
database is used. This module owns the folder layout and the helpers for
safe file names.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from backend.config import AI_MODELS_DIR, AI_MODEL_SUBDIRS, STORAGE_DIR, STORAGE_SUBDIRS
from backend.utils.logger import get_logger

logger = get_logger(__name__)

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def ensure_storage() -> dict[str, Path]:
    """Create the storage and AI model folders. Returns the folder paths."""
    folders: dict[str, Path] = {}
    for name in STORAGE_SUBDIRS:
        path = STORAGE_DIR / name
        path.mkdir(parents=True, exist_ok=True)
        folders[name] = path
    for name in AI_MODEL_SUBDIRS:
        (AI_MODELS_DIR / name).mkdir(parents=True, exist_ok=True)
    logger.info("Storage ready at %s", STORAGE_DIR)
    return folders


def storage_dir(name: str) -> Path:
    """Return one storage subfolder and create it if needed."""
    if name not in STORAGE_SUBDIRS:
        raise ValueError(f"Unknown storage folder: {name}")
    path = STORAGE_DIR / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def storage_status() -> dict[str, bool]:
    """Report which storage folders exist. Used by the health endpoint."""
    return {name: (STORAGE_DIR / name).is_dir() for name in STORAGE_SUBDIRS}


def safe_filename(original: str, fallback: str = "file") -> str:
    """Return a safe file name with no path parts.

    The name keeps its extension but loses every unsafe character. The result
    can never point outside the storage folder.
    """
    name = Path(str(original or "")).name
    name = _SAFE_NAME.sub("_", name).strip("._")
    if not name:
        name = fallback
    return name


def unique_name(suffix: str = "") -> str:
    """Return a collision-free internal name, for example a new project id."""
    return f"{uuid.uuid4().hex}{suffix}"
