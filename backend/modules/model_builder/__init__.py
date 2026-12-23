"""3D model generation: turns an analysis into real meshes.

Phase 4 of Image3D Studio.
"""

from backend.modules.model_builder.builder import (
    DEFAULT_DEPTH_FACTOR,
    DEFAULT_RESOLUTION,
    ModelBuildError,
    build_model,
)
from backend.modules.model_builder.service import (
    ModelNotFound,
    build_upload_model,
    latest_model,
    load_model,
    part_geometry,
)

__all__ = [
    "DEFAULT_DEPTH_FACTOR",
    "DEFAULT_RESOLUTION",
    "ModelBuildError",
    "ModelNotFound",
    "build_model",
    "build_upload_model",
    "latest_model",
    "load_model",
    "part_geometry",
]
