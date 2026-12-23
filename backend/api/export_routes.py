"""Export endpoints.

POST /api/uploads/{id}/export            write GLB, GLTF, OBJ and STL files
GET  /api/exports                        list the saved exports, newest first
GET  /api/exports/{id}                   the saved facts of one export
GET  /api/exports/{id}/files/{file_name} download one file
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.modules.exporter.service import (
    ExportError,
    ExportNotFound,
    export_file,
    export_model,
    list_exports,
    load_export,
)
from backend.api.render_routes import RenderMaterial

router = APIRouter(tags=["exports"])


class ExportRequest(BaseModel):
    """Which model to export, with which material values."""

    model_id: str = Field(min_length=1, max_length=64)
    materials: dict[str, RenderMaterial] = Field(default_factory=dict)


@router.post("/uploads/{upload_id}/export", status_code=201)
def create_export(upload_id: str, body: ExportRequest) -> dict:
    """Export the model to GLB, GLTF, OBJ and STL files in local storage."""
    try:
        return export_model(
            upload_id,
            body.model_id,
            materials=body.model_dump()["materials"],
        )
    except ExportError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/exports")
def get_exports(limit: int = 50) -> dict:
    """List the saved exports, newest first."""
    return {"exports": list_exports(limit=min(max(limit, 1), 200))}


@router.get("/exports/{export_id}")
def get_export(export_id: str) -> dict:
    """Return the saved facts of one export."""
    try:
        return load_export(export_id)
    except ExportNotFound as error:
        raise HTTPException(status_code=404, detail="Export not found.") from error


@router.get("/exports/{export_id}/files/{file_name}")
def get_export_file(export_id: str, file_name: str) -> FileResponse:
    """Download one file of one export."""
    try:
        path, media_type = export_file(export_id, file_name)
    except ExportNotFound as error:
        raise HTTPException(status_code=404, detail="Export file not found.") from error
    return FileResponse(
        path,
        media_type=media_type,
        filename=file_name,
        headers={"Cache-Control": "no-store"},
    )
