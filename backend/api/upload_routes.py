"""Image upload endpoints.

POST   /api/uploads              upload one image (multipart field ``file``)
GET    /api/uploads              list the newest uploads
GET    /api/uploads/{id}         metadata of one upload
GET    /api/uploads/{id}/file    the saved original image (for the preview)
"""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from backend.config import get_settings
from backend.modules.image_upload.service import (
    UploadNotFound,
    list_records,
    load_record,
    original_path,
    save_upload,
)
from backend.modules.image_upload.validator import UploadValidationError
from backend.utils.logger import get_logger

router = APIRouter(tags=["uploads"])
logger = get_logger(__name__)

_CHUNK = 1024 * 1024


async def _read_limited(file: UploadFile, max_bytes: int) -> bytes:
    """Read the upload, and stop at once when it is too large.

    Reading in chunks means a 1 GB file never sits in memory.
    """
    chunks: list[bytes] = []
    received = 0
    while True:
        chunk = await file.read(_CHUNK)
        if not chunk:
            break
        received += len(chunk)
        if received > max_bytes:
            raise UploadValidationError(
                f"The file is larger than the {max_bytes / (1024 * 1024):g} MB limit.",
                status_code=413,
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/uploads", status_code=201)
async def create_upload(file: UploadFile = File(...)) -> dict:
    """Validate the image, save the original and return its metadata."""
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    try:
        data = await _read_limited(file, max_bytes)
        record = save_upload(file.filename or "", data, max_bytes)
    except UploadValidationError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error
    finally:
        await file.close()

    logger.info(
        "Upload %s saved: %s (%sx%s, %d bytes)",
        record["id"],
        record["original_filename"],
        record["width"],
        record["height"],
        record["file_size"],
    )
    return record


@router.get("/uploads")
def list_uploads(limit: int = 20) -> dict:
    """List the newest uploads. Useful for a later project picker."""
    return {"uploads": list_records(limit=min(max(limit, 1), 200))}


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: str) -> dict:
    """Return the metadata of one upload."""
    try:
        return load_record(upload_id)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail="Upload not found.") from error


@router.get("/uploads/{upload_id}/file")
def get_upload_file(upload_id: str) -> FileResponse:
    """Return the saved original image, byte for byte."""
    try:
        record = load_record(upload_id)
        path = original_path(record)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail="Upload not found.") from error

    return FileResponse(
        path,
        media_type=record["mime_type"],
        headers={
            "Cache-Control": "no-store",
            "X-Image-Width": str(record["width"]),
            "X-Image-Height": str(record["height"]),
        },
    )
