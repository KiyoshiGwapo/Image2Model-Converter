"""Image analysis endpoints.

POST /api/uploads/{id}/analyze              analyse the upload (or return the cache)
GET  /api/uploads/{id}/analysis             the saved analysis result
GET  /api/uploads/{id}/analysis/overlay     the image with the components drawn
GET  /api/uploads/{id}/analysis/masks/{cid} the mask PNG of one component
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from backend.modules.image_analysis.analysis import MAX_COMPONENTS
from backend.modules.image_analysis.service import (
    AnalysisError,
    AnalysisNotFound,
    analyze_upload,
    load_analysis,
    mask_file,
    overlay_file,
)
from backend.modules.image_upload.service import UploadNotFound

router = APIRouter(tags=["analysis"])

_NOT_FOUND = "Upload not found."
_NO_ANALYSIS = "This image is not analyzed yet."


@router.post("/uploads/{upload_id}/analyze")
def analyze(
    upload_id: str,
    force: bool = False,
    max_components: int = Query(default=MAX_COMPONENTS, ge=1, le=30),
) -> dict:
    """Analyse the saved image and return its components, masks and quality."""
    try:
        return analyze_upload(
            upload_id, force=force, max_components=max_components
        )
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except AnalysisError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/uploads/{upload_id}/analysis")
def get_analysis(upload_id: str) -> dict:
    """Return the saved analysis of one upload."""
    try:
        return load_analysis(upload_id)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except AnalysisNotFound as error:
        raise HTTPException(status_code=404, detail=_NO_ANALYSIS) from error


@router.get("/uploads/{upload_id}/analysis/overlay")
def get_overlay(upload_id: str) -> FileResponse:
    """Return the overlay image: the components drawn on the original."""
    try:
        path = overlay_file(upload_id)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except AnalysisNotFound as error:
        raise HTTPException(status_code=404, detail=_NO_ANALYSIS) from error
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/uploads/{upload_id}/analysis/masks/{component_id}")
def get_mask(upload_id: str, component_id: str) -> FileResponse:
    """Return the mask of one component as a PNG image."""
    try:
        path = mask_file(upload_id, component_id)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except AnalysisNotFound as error:
        raise HTTPException(
            status_code=404, detail="Component mask not found."
        ) from error
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})
