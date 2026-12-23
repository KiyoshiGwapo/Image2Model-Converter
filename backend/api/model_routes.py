"""3D model endpoints.

POST /api/uploads/{id}/model              build a model from the analysis
GET  /api/models/{model_id}               metadata of one model
GET  /api/models/{model_id}/parts/{p01}   vertices, faces and normals of a part
GET  /api/uploads/{id}/model              the newest model of one upload
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from backend.modules.image_upload.service import UploadNotFound
from backend.modules.model_builder.builder import (
    DEFAULT_DEPTH_FACTOR,
    DEFAULT_RESOLUTION,
    MAX_DEPTH_FACTOR,
    MAX_RESOLUTION,
    MIN_DEPTH_FACTOR,
    MIN_RESOLUTION,
    ModelBuildError,
)
from backend.modules.model_builder.service import (
    ModelNotFound,
    build_upload_model,
    latest_model,
    load_model,
    part_geometry,
)

router = APIRouter(tags=["models"])

_NOT_FOUND = "Upload not found."


@router.post("/uploads/{upload_id}/model")
def create_model(
    upload_id: str,
    depth: float = Query(default=DEFAULT_DEPTH_FACTOR, ge=MIN_DEPTH_FACTOR, le=MAX_DEPTH_FACTOR),
    resolution: int = Query(default=DEFAULT_RESOLUTION, ge=MIN_RESOLUTION, le=MAX_RESOLUTION),
) -> dict:
    """Build a real 3D model from the saved image analysis."""
    try:
        return build_upload_model(upload_id, depth=depth, resolution=resolution)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    except ModelBuildError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/uploads/{upload_id}/model")
def get_upload_model(upload_id: str) -> dict:
    """Return the newest model of one upload, or 404."""
    try:
        model = latest_model(upload_id)
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail=_NOT_FOUND) from error
    if model is None:
        raise HTTPException(status_code=404, detail="This image has no model yet.")
    return model


@router.get("/models/{model_id}")
def get_model(model_id: str) -> dict:
    """Return the metadata of one model."""
    try:
        return load_model(model_id)
    except ModelNotFound as error:
        raise HTTPException(status_code=404, detail="Model not found.") from error


@router.get("/models/{model_id}/parts/{part_id}")
def get_part(model_id: str, part_id: str) -> dict:
    """Return the mesh data of one part."""
    try:
        return part_geometry(model_id, part_id)
    except ModelNotFound as error:
        raise HTTPException(status_code=404, detail="Part not found.") from error
