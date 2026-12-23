"""Image analysis: background separation, component detection and masks.

Phase 3 of Image3D Studio. The analysis reads the saved original image and
produces the data that Phase 4 uses to build geometry. No AI model is used
yet; the detection is a deterministic OpenCV pipeline.
"""

from backend.modules.image_analysis.analysis import Analysis, analyze_image
from backend.modules.image_analysis.service import (
    AnalysisError,
    AnalysisNotFound,
    analyze_upload,
    load_analysis,
    mask_file,
    overlay_file,
)

__all__ = [
    "Analysis",
    "AnalysisError",
    "AnalysisNotFound",
    "analyze_image",
    "analyze_upload",
    "load_analysis",
    "mask_file",
    "overlay_file",
]
