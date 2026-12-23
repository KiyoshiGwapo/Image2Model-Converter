"""Save, read and list uploaded images.

Each upload gets its own folder::

    storage/uploads/<32 hex id>/original.png
    storage/uploads/<32 hex id>/metadata.json

The original bytes are written as they arrived. They are never re-encoded, so
the source image stays unchanged.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from backend.modules.image_upload.validator import ImageInfo, inspect_image
from backend.utils.file_manager import safe_filename, storage_dir, unique_name

UPLOAD_ID_RE = re.compile(r"^[0-9a-f]{32}$")
METADATA_NAME = "metadata.json"
_STORED_NAMES = {"PNG": "original.png", "JPEG": "original.jpg", "WEBP": "original.webp"}


class UploadNotFound(Exception):
    """The upload id is unknown or the saved files are gone."""


def upload_root() -> Path:
    """Return ``storage/uploads`` and create it if needed."""
    return storage_dir("uploads")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_metadata(folder: Path, record: dict) -> None:
    """Write metadata.json in one step, so a crash never leaves half a file."""
    target = folder / METADATA_NAME
    temporary = folder / f"{METADATA_NAME}.tmp"
    temporary.write_text(json.dumps(record, indent=2), encoding="utf-8")
    temporary.replace(target)


def save_upload(filename: str, data: bytes, max_bytes: int) -> dict:
    """Validate and save one image. Return its metadata record."""
    info: ImageInfo = inspect_image(data, filename, max_bytes)

    upload_id = unique_name()
    folder = upload_root() / upload_id
    folder.mkdir(parents=True, exist_ok=False)

    stored_name = _STORED_NAMES[info.format]
    original = folder / stored_name
    original.write_bytes(data)

    record = {
        "id": upload_id,
        "original_filename": safe_filename(filename, fallback=f"image{stored_name[-4:]}"),
        "stored_name": stored_name,
        "format": info.format,
        "mime_type": info.mime_type,
        "width": info.width,
        "height": info.height,
        "mode": info.mode,
        "has_alpha": info.has_alpha,
        "is_animated": info.is_animated,
        "extension_mismatch": info.extension_mismatch,
        "file_size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "uploaded_at": _now(),
        "exif": info.exif,
        "file_url": f"/api/uploads/{upload_id}/file",
    }
    _write_metadata(folder, record)
    return record


def _folder(upload_id: str) -> Path:
    """Return an upload folder, or raise ``UploadNotFound``.

    The id must be 32 lowercase hex characters. No other value reaches the
    file system, so ``../`` and absolute paths cannot escape the storage root.
    """
    if not UPLOAD_ID_RE.match(upload_id or ""):
        raise UploadNotFound(upload_id)
    folder = upload_root() / upload_id
    if not folder.is_dir():
        raise UploadNotFound(upload_id)
    return folder


def load_record(upload_id: str) -> dict:
    """Return the saved metadata for one upload."""
    metadata = _folder(upload_id) / METADATA_NAME
    if not metadata.is_file():
        raise UploadNotFound(upload_id)
    try:
        record = json.loads(metadata.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise UploadNotFound(upload_id) from error
    return record


def original_path(record: dict) -> Path:
    """Return the saved original file of a record."""
    path = _folder(str(record.get("id", ""))) / str(record.get("stored_name", ""))
    if not path.is_file():
        raise UploadNotFound(record.get("id", ""))
    return path


def list_records(limit: int = 20) -> list[dict]:
    """Return the newest uploads first. Used by the upload list endpoint."""
    records: list[dict] = []
    for folder in upload_root().iterdir():
        if not folder.is_dir() or not UPLOAD_ID_RE.match(folder.name):
            continue
        try:
            records.append(load_record(folder.name))
        except UploadNotFound:
            continue
    records.sort(key=lambda item: item.get("uploaded_at", ""), reverse=True)
    return records[: max(1, limit)]
