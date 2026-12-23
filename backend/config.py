"""Central configuration for Image3D Studio.

Every path is absolute, so the app behaves the same when it is started with
``run.py``, with ``uvicorn``, or from a future PyInstaller bundle.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = BASE_DIR / "backend"
FRONTEND_DIR = BASE_DIR / "frontend"
DOCS_DIR = BASE_DIR / "docs"
AI_MODELS_DIR = BASE_DIR / "ai_models"

# Override with IMAGE3D_STORAGE_DIR to keep user data outside the source tree.
STORAGE_DIR = Path(os.getenv("IMAGE3D_STORAGE_DIR", str(BASE_DIR / "storage"))).resolve()

# One folder per kind of data. Created at startup by utils.file_manager.
STORAGE_SUBDIRS = (
    "uploads",
    "projects",
    "generated_models",
    "textures",
    "masks",
    "depth_maps",
    "renders",
    "exports",
)

# AI model weight folders. Weights are never downloaded automatically.
AI_MODEL_SUBDIRS = (
    "segmentation",
    "depth",
    "image_to_3d",
)

APP_NAME = "Image3D Studio"
APP_VERSION = "0.1.0"
API_PREFIX = "/api"

# The server binds to localhost by default and must not be exposed publicly.
LOCAL_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
]


class Settings(BaseModel):
    """Runtime settings. Values come from environment variables when set."""

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"
    reload: bool = False
    max_upload_mb: int = 25
    allowed_origins: list[str] = list(LOCAL_ORIGINS)


def get_settings() -> Settings:
    """Read settings from the environment, with safe local defaults."""
    return Settings(
        host=os.getenv("IMAGE3D_HOST", "127.0.0.1"),
        port=int(os.getenv("IMAGE3D_PORT", "8000")),
        log_level=os.getenv("IMAGE3D_LOG_LEVEL", "INFO").upper(),
        reload=os.getenv("IMAGE3D_RELOAD", "0") == "1",
        max_upload_mb=int(os.getenv("IMAGE3D_MAX_UPLOAD_MB", "25")),
        allowed_origins=[
            origin.strip()
            for origin in os.getenv(
                "IMAGE3D_ALLOWED_ORIGINS", ",".join(LOCAL_ORIGINS)
            ).split(",")
            if origin.strip()
        ],
    )
