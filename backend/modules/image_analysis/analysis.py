"""Run the full image analysis on one image.

The result is plain JSON-safe data, plus the arrays the service saves as PNG:

* one mask for each component,
* one overlay image that shows the components on the original picture.

The result is the input of Phase 4 (3D generation).
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from backend.modules.image_analysis.preprocess import WorkingImage, prepare
from backend.modules.image_analysis.segmentation import (
    extract_components,
    foreground_mask,
    foreground_report,
)

ANALYSIS_VERSION = 1

# One colour for each component in the overlay image.
PALETTE = (
    (75, 123, 245),
    (138, 92, 240),
    (72, 199, 142),
    (240, 169, 72),
    (239, 111, 111),
    (56, 189, 248),
    (244, 114, 182),
    (163, 230, 53),
    (250, 204, 21),
    (45, 212, 191),
    (167, 139, 250),
    (251, 146, 60),
)

# Below this Laplacian variance a photo is probably blurry.
SHARP_LIMIT = 40.0
MAX_COMPONENTS = 12


@dataclass
class Analysis:
    """The result of one analysis. ``masks`` and ``overlay`` are saved to disk."""

    result: dict
    masks: dict[str, np.ndarray]
    overlay: np.ndarray


def _quality(working: WorkingImage, component_count: int, warnings: list[str]) -> dict:
    """Return simple image quality facts and their warnings."""
    grey = cv2.cvtColor(working.rgb, cv2.COLOR_RGB2GRAY)
    sharpness = float(cv2.Laplacian(grey, cv2.CV_64F).var())
    brightness = float(grey.mean())
    contrast = float(grey.std())

    if sharpness < SHARP_LIMIT:
        warnings.append("The image is blurry, so the shapes may be rough.")
    if brightness < 40:
        warnings.append("The image is very dark.")
    if brightness > 225:
        warnings.append("The image is very bright.")
    if component_count == 0:
        warnings.append("No component was found in the image.")

    return {
        "sharpness": round(sharpness, 2),
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "is_sharp": sharpness >= SHARP_LIMIT,
    }


def _overlay(
    working: WorkingImage, components: list[dict], masks: dict[str, np.ndarray]
) -> np.ndarray:
    """Draw the components on the image: a tint, an outline and its number."""
    canvas = working.rgb.copy()
    for index, component in enumerate(components):
        colour = PALETTE[index % len(PALETTE)]
        mask = masks[component["id"]] > 0
        if not mask.any():
            continue
        tint = np.empty((1, 1, 3), dtype=np.float32)
        tint[0, 0] = colour
        canvas[mask] = (0.55 * canvas[mask] + 0.45 * tint[0, 0]).astype(np.uint8)

        contour = cv2.findContours(
            masks[component["id"]], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )[0]
        if contour:
            cv2.drawContours(canvas, contour, -1, colour, 2)

        centre = component["centroid"]
        point = (
            int(centre["x"] * working.width),
            int(centre["y"] * working.height),
        )
        cv2.putText(
            canvas,
            str(index + 1),
            (point[0] - 6, point[1] + 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (17, 20, 26),
            3,
            cv2.LINE_AA,
        )
        cv2.putText(
            canvas,
            str(index + 1),
            (point[0] - 6, point[1] + 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
    return canvas


def analyze_image(data: bytes, max_components: int = MAX_COMPONENTS) -> Analysis:
    """Analyse one image. Raises ``ValueError`` when it cannot be read."""
    working = prepare(data)
    mask, background, warnings = foreground_mask(working)
    components, masks, ignored = extract_components(
        working, mask, max_components=max_components
    )

    if ignored:
        warnings.append(
            f"{ignored} small region(s) were ignored. Only the largest "
            f"{len(components)} components are used."
        )

    quality = _quality(working, len(components), warnings)
    foreground = foreground_report(working, mask)
    foreground.pop("outline", None)

    result = {
        "version": ANALYSIS_VERSION,
        "image": {
            "width": working.original_width,
            "height": working.original_height,
            "work_width": working.width,
            "work_height": working.height,
            "scale": round(working.scale, 6),
        },
        "background": background,
        "foreground": foreground,
        "components": components,
        "quality": quality,
        "warnings": warnings,
    }

    return Analysis(result=result, masks=masks, overlay=_overlay(working, components, masks))
