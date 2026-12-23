"""Find the foreground and the components of the image.

The method is deterministic and needs no AI model:

* If the image has real transparency, the alpha channel is the foreground.
* Otherwise the border colour is the background. Pixels that differ from it
  (in the CIELAB colour space) are the foreground. A few morphology steps
  remove noise and small holes.

The foreground is then split with 8-way connected components. Every component
is reported with its mask, its contour polygon, its colour and its size.
"""

from __future__ import annotations

import cv2
import numpy as np

from backend.modules.image_analysis.preprocess import ALPHA_SOLID, WorkingImage

# A region smaller than this share of the image is not reported.
MIN_COMPONENT_RATIO = 0.0015
MIN_COMPONENT_AREA = 24

# Colour distance in CIELAB that separates foreground from background.
MIN_COLOUR_DISTANCE = 12.0


def _border_mask(shape: tuple[int, int]) -> np.ndarray:
    """Return a boolean mask of the outer band of the image."""
    height, width = shape
    band = max(1, min(height, width) // 50)
    mask = np.zeros((height, width), dtype=bool)
    mask[:band, :] = True
    mask[-band:, :] = True
    mask[:, :band] = True
    mask[:, -band:] = True
    return mask


def _median_colour(pixels: np.ndarray) -> np.ndarray:
    """Return the median colour of a list of RGB pixels."""
    return np.median(pixels.reshape(-1, 3), axis=0)


def _lab(pixels: np.ndarray) -> np.ndarray:
    """Convert an RGB image or one pixel to CIELAB floats."""
    rgb = np.ascontiguousarray(pixels.astype(np.uint8))
    if rgb.ndim == 1:
        rgb = rgb.reshape(1, 1, 3)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)


def hex_colour(rgb_pixels: np.ndarray) -> str:
    """Return a #rrggbb string for one RGB colour."""
    red, green, blue = (int(round(float(value))) for value in rgb_pixels[:3])
    return f"#{red:02x}{green:02x}{blue:02x}"


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill areas that the foreground encloses completely."""
    height, width = mask.shape
    flood = mask.copy()
    canvas = np.zeros((height + 2, width + 2), dtype=np.uint8)
    cv2.floodFill(flood, canvas, (0, 0), 255)
    holes = cv2.bitwise_not(flood)
    return cv2.bitwise_or(mask, holes)


def _clean(mask: np.ndarray) -> np.ndarray:
    """Remove speckles, close small gaps and fill holes."""
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return _fill_holes(mask)


def _remove_background(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Separate the object from a plain background.

    Returns the mask, the background colour and the colour distance that was
    used as a threshold.
    """
    border = _border_mask(rgb.shape[:2])
    background = _median_colour(rgb[border])

    lab = _lab(rgb)
    distance = np.linalg.norm(lab - _lab(background)[0, 0], axis=2)

    noise = float(np.median(distance[border]))
    if noise < 4.0:
        # A very even border is a plain background. A low threshold is safe.
        threshold = MIN_COLOUR_DISTANCE
    else:
        peak = float(distance.max()) or 1.0
        scaled = np.clip(distance * (255.0 / peak), 0, 255).astype(np.uint8)
        otsu = cv2.threshold(scaled, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0]
        threshold = max(MIN_COLOUR_DISTANCE, float(otsu) * peak / 255.0)

    mask = (distance > threshold).astype(np.uint8) * 255
    return _clean(mask), background, threshold


def foreground_mask(
    working: WorkingImage,
) -> tuple[np.ndarray, dict, list[str]]:
    """Return the foreground mask, a background report and warnings."""
    warnings: list[str] = []

    if working.alpha is not None:
        mask = np.where(working.alpha >= ALPHA_SOLID, 255, 0).astype(np.uint8)
        background = {"removed": True, "method": "alpha", "colour": None}
    else:
        mask, colour, _ = _remove_background(working.rgb)
        background = {
            "removed": True,
            "method": "border-colour",
            "colour": hex_colour(colour),
        }

    coverage = float((mask > 0).mean())
    if coverage < 0.01 or coverage > 0.99:
        # The object fills the frame, or no background could be found. Use
        # the whole image and say so, instead of dropping the object.
        mask = np.full(mask.shape, 255, dtype=np.uint8)
        background = {"removed": False, "method": "none", "colour": None}
        warnings.append(
            "The background is not clearly separated. The whole image is used as one shape."
        )

    return mask, background, warnings


def _bbox(mask: np.ndarray) -> dict:
    """Return the bounding box of a mask as a 0..1 rectangle."""
    rows, columns = np.nonzero(mask)
    height, width = mask.shape
    if rows.size == 0:
        return {"x": 0.0, "y": 0.0, "width": 0.0, "height": 0.0}
    x0, x1 = int(columns.min()), int(columns.max())
    y0, y1 = int(rows.min()), int(rows.max())
    return {
        "x": round(x0 / width, 5),
        "y": round(y0 / height, 5),
        "width": round((x1 - x0 + 1) / width, 5),
        "height": round((y1 - y0 + 1) / height, 5),
    }


def _pixel_bbox(mask: np.ndarray) -> dict:
    """Return the bounding box of a mask in work pixels."""
    rows, columns = np.nonzero(mask)
    if rows.size == 0:
        return {"x": 0, "y": 0, "width": 0, "height": 0}
    x0, x1 = int(columns.min()), int(columns.max())
    y0, y1 = int(rows.min()), int(rows.max())
    return {"x": x0, "y": y0, "width": x1 - x0 + 1, "height": y1 - y0 + 1}


def _outline(mask: np.ndarray) -> np.ndarray:
    """Return the largest contour of a mask, as a list of points."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return np.empty((0, 1, 2), dtype=np.int32)
    return max(contours, key=cv2.contourArea)


def _polygon(contour: np.ndarray, width: int, height: int) -> list[list[float]]:
    """Simplify a contour and return it as 0..1 points."""
    if len(contour) < 3:
        return []
    epsilon = max(1.0, 0.004 * cv2.arcLength(contour, True))
    approx = cv2.approxPolyDP(contour, epsilon, True)
    if len(approx) < 3:
        approx = contour
    return [
        [round(float(point[0][0]) / width, 5), round(float(point[0][1]) / height, 5)]
        for point in approx
    ]


def extract_components(
    working: WorkingImage,
    mask: np.ndarray,
    max_components: int = 12,
) -> tuple[list[dict], dict[str, np.ndarray], int]:
    """Split the foreground into components.

    Returns the component records, the mask of each component and the number
    of small regions that were ignored.
    """
    height, width = mask.shape
    frame_area = height * width
    min_area = max(MIN_COMPONENT_AREA, int(round(frame_area * MIN_COMPONENT_RATIO)))

    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        (mask > 0).astype(np.uint8), connectivity=8
    )
    candidates: list[tuple[int, int]] = []
    for label in range(1, count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area >= min_area:
            candidates.append((area, label))
    candidates.sort(key=lambda item: item[0], reverse=True)

    kept = candidates[:max_components]
    ignored = len(candidates) - len(kept)

    components: list[dict] = []
    masks: dict[str, np.ndarray] = {}
    scale = working.scale or 1.0

    for index, (area, label) in enumerate(kept, start=1):
        component_id = f"c{index:02d}"
        component_mask = np.where(labels == label, 255, 0).astype(np.uint8)
        masks[component_id] = component_mask

        contour = _outline(component_mask)
        polygon = _polygon(contour, width, height)
        box = _bbox(component_mask)
        pixel_box = _pixel_bbox(component_mask)

        pixels = working.rgb[component_mask > 0]
        mean_colour = pixels.mean(axis=0) if pixels.size else np.zeros(3)

        # Measure the filled shape itself, so its area is never above 100 %.
        rows, columns = np.nonzero(component_mask)
        points = np.column_stack((columns, rows)).astype(np.int32)
        hull_area = float(cv2.contourArea(cv2.convexHull(points))) if len(points) else 0.0

        components.append(
            {
                "id": component_id,
                "name": f"Component {index}",
                "role": "primary" if index == 1 else "part",
                "area_work_px": area,
                "area_source_px": int(round(area / (scale * scale))),
                "area_ratio": round(area / frame_area, 5),
                "local_ratio": round(area / max(1, int((mask > 0).sum())), 5),
                "bbox": box,
                "bbox_work_px": pixel_box,
                "bbox_source_px": {
                    key: int(round(value / scale)) for key, value in pixel_box.items()
                },
                "centroid": {
                    "x": round((pixel_box["x"] + pixel_box["width"] / 2) / width, 5),
                    "y": round((pixel_box["y"] + pixel_box["height"] / 2) / height, 5),
                },
                "colour": hex_colour(mean_colour),
                "mean_rgb": [int(round(float(value))) for value in mean_colour],
                "polygon": polygon,
                "outline_points": len(polygon),
                # Pixel centres make the hull area a little small, so cap it.
                "solidity": round(min(1.0, area / hull_area), 3) if hull_area > 0 else 0.0,
                "touches_edge": bool(
                    pixel_box["x"] == 0
                    or pixel_box["y"] == 0
                    or pixel_box["x"] + pixel_box["width"] >= width
                    or pixel_box["y"] + pixel_box["height"] >= height
                ),
            }
        )

    return components, masks, ignored


def foreground_report(working: WorkingImage, mask: np.ndarray) -> dict:
    """Describe the foreground as a whole."""
    area = int((mask > 0).sum())
    frame_area = working.width * working.height
    contour = _outline(mask)
    return {
        "coverage": round(area / frame_area, 5) if frame_area else 0.0,
        "area_work_px": area,
        "bbox": _bbox(mask),
        "outline": _polygon(contour, working.width, working.height),
    }
