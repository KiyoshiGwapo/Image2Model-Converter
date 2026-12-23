"""Render endpoints.

POST /api/uploads/{id}/render       render the model with its materials
GET  /api/renders                   list the saved renders, newest first
GET  /api/renders/{id}              the saved facts of one render
GET  /api/renders/{id}/image        the PNG image
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.modules.renderer.service import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    MAX_SIZE,
    MIN_SIZE,
    RenderError,
    RenderNotFound,
    list_renders,
    load_render,
    render_image,
    render_model,
)

router = APIRouter(tags=["renders"])

ViewName = Literal["default", "front", "back", "left", "right", "top", "bottom"]


class RenderMaterial(BaseModel):
    """One material, as the browser sends it."""

    colour: str = Field(default="#c8d0dc", pattern=r"^#[0-9a-fA-F]{6}$")
    roughness: float = Field(default=0.45, ge=0, le=1)
    metalness: float = Field(default=0.05, ge=0, le=1)


class RenderRequest(BaseModel):
    """What to render, and how."""

    model_id: str = Field(min_length=1, max_length=64)
    materials: dict[str, RenderMaterial] = Field(default_factory=dict)
    width: int = Field(default=DEFAULT_WIDTH, ge=MIN_SIZE, le=MAX_SIZE)
    height: int = Field(default=DEFAULT_HEIGHT, ge=MIN_SIZE, le=MAX_SIZE)
    view: ViewName = "default"


@router.post("/uploads/{upload_id}/render", status_code=201)
def create_render(upload_id: str, body: RenderRequest) -> dict:
    """Render the model and save a PNG in the local storage folder."""
    try:
        return render_model(
            upload_id,
            body.model_id,
            materials=body.model_dump()["materials"],
            width=body.width,
            height=body.height,
            view=body.view,
        )
    except RenderError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/renders")
def get_renders(limit: int = 50) -> dict:
    """List the saved renders, newest first."""
    return {"renders": list_renders(limit=min(max(limit, 1), 200))}


@router.get("/renders/{render_id}")
def get_render(render_id: str) -> dict:
    """Return the saved facts of one render."""
    try:
        return load_render(render_id)
    except RenderNotFound as error:
        raise HTTPException(status_code=404, detail="Render not found.") from error


@router.get("/renders/{render_id}/image")
def get_render_image(render_id: str) -> FileResponse:
    """Return the PNG image of one render."""
    try:
        path = render_image(render_id)
    except RenderNotFound as error:
        raise HTTPException(status_code=404, detail="Render not found.") from error
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})
