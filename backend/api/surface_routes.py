"""Surface endpoints.

GET  /api/uploads/{id}/surface          the geometry of the textured surface
POST /api/uploads/{id}/surface/render   render the surface to a PNG image
POST /api/uploads/{id}/surface/export   write the 3D files and texture maps

A material that is not made yet is made first.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field

from backend.api.render_routes import ViewName
from backend.modules.exporter.service import ExportError
from backend.modules.exporter.surface import export_surface
from backend.modules.image_upload.service import UploadNotFound
from backend.modules.material_maker.service import MaterialError, MaterialNotFound
from backend.modules.material_maker.settings import SurfaceSettings
from backend.modules.renderer.service import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    MAX_SIZE,
    MIN_SIZE,
    RenderError,
)
from backend.modules.renderer.surface import load_surface, render_surface

router = APIRouter(tags=["surface"])

_DEFAULTS = SurfaceSettings()


class SurfaceRenderRequest(SurfaceSettings):
    """The surface settings, the image size and the view."""

    width: int = Field(default=DEFAULT_WIDTH, ge=MIN_SIZE, le=MAX_SIZE)
    height: int = Field(default=DEFAULT_HEIGHT, ge=MIN_SIZE, le=MAX_SIZE)
    view: ViewName = "default"


@contextmanager
def _http_errors() -> Iterator[None]:
    """Turn the errors of the services into HTTP errors."""
    try:
        yield
    except UploadNotFound as error:
        raise HTTPException(status_code=404, detail="Upload not found.") from error
    except MaterialNotFound as error:
        raise HTTPException(status_code=404, detail="This image has no material yet.") from error
    except (MaterialError, RenderError, ExportError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/uploads/{upload_id}/surface")
def get_surface(
    upload_id: str,
    shape: Literal["slab", "sphere", "cube"] = _DEFAULTS.shape,
    bump: float = Query(_DEFAULTS.bump, ge=0.0, le=1.0),
    repeat: int = Query(_DEFAULTS.repeat, ge=1, le=6),
    invert: bool = _DEFAULTS.invert,
) -> dict:
    """Return the mesh of the surface as flat lists. No model is saved."""
    settings = SurfaceSettings(shape=shape, bump=bump, repeat=repeat, invert=invert)
    with _http_errors():
        surface = load_surface(upload_id, settings)

    def flat(values):
        return values.astype(float).round(5).ravel().tolist()

    return {
        "shape": surface.shape,
        "vertices": flat(surface.vertices),
        "normals": flat(surface.normals),
        "uvs": flat(surface.uvs),
        "indices": surface.faces.ravel().tolist(),
        "size": surface.size,
        "statistics": {"vertices": len(surface.vertices), "triangles": len(surface.faces)},
    }


@router.post("/uploads/{upload_id}/surface/render", status_code=201)
def create_surface_render(upload_id: str, body: SurfaceRenderRequest) -> dict:
    """Render the surface and save a PNG in the local storage folder."""
    settings = SurfaceSettings(**body.model_dump(exclude={"width", "height", "view"}))
    with _http_errors():
        return render_surface(
            upload_id, settings, width=body.width, height=body.height, view=body.view
        )


@router.post("/uploads/{upload_id}/surface/export", status_code=201)
def create_surface_export(upload_id: str, body: SurfaceSettings) -> dict:
    """Export the surface to 3D files and texture maps in local storage."""
    with _http_errors():
        return export_surface(upload_id, body)
