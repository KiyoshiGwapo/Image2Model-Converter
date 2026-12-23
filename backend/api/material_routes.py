"""Material endpoints.

POST /api/uploads/{id}/material               make the material (or return the cache)
GET  /api/uploads/{id}/material               the saved material record
GET  /api/uploads/{id}/material/maps/{name}   one texture map as a PNG image
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from backend.modules.image_upload.service import UploadNotFound
from backend.modules.material_maker.service import (
    MaterialError,
    MaterialNotFound,
    load_material,
    make_material,
    map_file,
)

router = APIRouter(tags=["material"])

_NOT_FOUND = "Upload not found."
_NO_MATERIAL = "This image has no material yet."


@router.post("/uploads/{upload_id}/material")
def create_material(upload_id: str, force: bool = False) -> dict:
    """Make the colours and texture maps of the saved image."""
    try:
        return make_material(upload_id, force=force)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except MaterialError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/uploads/{upload_id}/material")
def get_material(upload_id: str) -> dict:
    """Return the saved material of one upload."""
    try:
        return load_material(upload_id)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except MaterialNotFound as error:
        raise HTTPException(status_code=404, detail=_NO_MATERIAL) from error


@router.get("/uploads/{upload_id}/material/maps/{name}")
def get_map(upload_id: str, name: str) -> FileResponse:
    """Return one texture map."""
    try:
        path = map_file(upload_id, name)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except MaterialNotFound as error:
        raise HTTPException(status_code=404, detail=_NO_MATERIAL) from error
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})
