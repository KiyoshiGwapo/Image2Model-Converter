"""Project endpoints.

POST /api/projects                  save a new project
PUT  /api/projects/{id}             save over an existing project
GET  /api/projects                  list saved projects
GET  /api/projects/{id}             the saved project JSON
GET  /api/projects/{id}/image       the project image (for the Open dialog)
POST /api/projects/{id}/open        open a project: copies into storage
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.modules.material_maker.settings import SurfaceSettings
from backend.modules.project_manager.material import save_material_project
from backend.modules.project_manager.service import (
    MAX_NAME,
    PART_ID_RE,
    ProjectError,
    ProjectNotFound,
    list_projects,
    load_project,
    open_project,
    project_image,
    save_project,
)

router = APIRouter(tags=["projects"])


class MaterialValues(BaseModel):
    """One material, as the browser sends it."""

    colour: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    roughness: float = Field(ge=0, le=1)
    metalness: float = Field(ge=0, le=1)


class HistoryEntry(BaseModel):
    """One undo step of a material edit."""

    model_config = ConfigDict(extra="ignore")

    label: str = Field(default="Material edit", max_length=60)
    partId: str = Field(pattern=r"^p\d{2}$")
    before: MaterialValues | None = None
    after: MaterialValues | None = None


class SaveProjectRequest(BaseModel):
    """The editor state that a project save keeps.

    An object project needs ``model_id``, a material project ``settings``.
    """

    kind: Literal["object", "material"] = "object"
    name: str = Field(min_length=1, max_length=MAX_NAME)
    upload_id: str
    model_id: str | None = None
    settings: SurfaceSettings | None = None
    materials: dict[str, MaterialValues] = Field(default_factory=dict)
    selected_part: str | None = Field(default=None, pattern=PART_ID_RE.pattern)
    history: list[HistoryEntry] = Field(default_factory=list)
    history_index: int = -1

    @model_validator(mode="after")
    def _needs_fields_of_kind(self) -> SaveProjectRequest:
        if self.kind == "object" and self.model_id is None:
            raise ValueError("An object project needs model_id.")
        if self.kind == "material" and self.settings is None:
            raise ValueError("A material project needs settings.")
        return self


def _bad(error: ProjectError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(error))


def _save(body: SaveProjectRequest, project_id: str | None = None) -> dict:
    """Save the project with the service of its kind."""
    data = body.model_dump()
    kind = data.pop("kind")
    settings = data.pop("settings")
    if kind == "material":
        return save_material_project(
            name=data["name"],
            upload_id=data["upload_id"],
            settings=settings,
            project_id=project_id,
        )
    return save_project(**data, project_id=project_id)


@router.post("/projects", status_code=201)
def create_project(body: SaveProjectRequest) -> dict:
    """Save a project: copy the image and what its kind needs to disk."""
    try:
        return _save(body)
    except ProjectError as error:
        raise _bad(error) from error


@router.put("/projects/{project_id}")
def update_project(project_id: str, body: SaveProjectRequest) -> dict:
    """Save over an existing project."""
    try:
        return _save(body, project_id)
    except ProjectNotFound as error:
        raise HTTPException(status_code=404, detail="Project not found.") from error
    except ProjectError as error:
        raise _bad(error) from error


@router.get("/projects")
def get_projects(limit: int = 50) -> dict:
    """List the saved projects, newest first."""
    return {"projects": list_projects(limit=min(max(limit, 1), 200))}


@router.get("/projects/{project_id}")
def get_project(project_id: str) -> dict:
    """Return the saved JSON of one project."""
    try:
        return load_project(project_id)
    except ProjectNotFound as error:
        raise HTTPException(status_code=404, detail="Project not found.") from error


@router.get("/projects/{project_id}/image")
def get_project_image(project_id: str) -> FileResponse:
    """Return the saved project image."""
    try:
        path, mime_type = project_image(project_id)
    except ProjectNotFound as error:
        raise HTTPException(status_code=404, detail="Project not found.") from error
    return FileResponse(path, media_type=mime_type, headers={"Cache-Control": "no-store"})


@router.post("/projects/{project_id}/open")
def open_saved_project(project_id: str) -> dict:
    """Open a project: make new copies in storage and return them."""
    try:
        return open_project(project_id)
    except ProjectNotFound as error:
        raise HTTPException(status_code=404, detail="Project not found.") from error
    except ProjectError as error:
        raise _bad(error) from error
