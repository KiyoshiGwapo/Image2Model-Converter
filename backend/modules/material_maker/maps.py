"""Make texture maps and the main colours from one photo.

The maps are estimates. Height comes from the lightness of the photo, so
bright is high. The normal map follows the OpenGL style (green points up).
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from backend.modules.image_analysis.preprocess import open_image

MAP_MAX_SIDE = 1024

_COLOUR_MAX_SIDE = 128
_COLOUR_CLUSTERS = 6
_COLOUR_MERGE_DISTANCE = 6.0
_SEED = 7


@dataclass
class MaterialMaps:
    """The maps of one photo as uint8 arrays, and its main colours."""

    basecolor: np.ndarray  # H x W x 3
    height: np.ndarray  # H x W
    normal: np.ndarray  # H x W x 3
    roughness: np.ndarray  # H x W
    colours: list[dict]


def _load_rgb(data: bytes) -> np.ndarray:
    """Decode the photo, put transparency on white and limit its size."""
    image = open_image(data)
    if image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    ):
        image = image.convert("RGBA")
        flat = Image.new("RGB", image.size, (255, 255, 255))
        flat.paste(image, mask=image.getchannel("A"))
        image = flat
    else:
        image = image.convert("RGB")

    scale = MAP_MAX_SIDE / max(image.size)
    if scale < 1.0:
        size = tuple(max(1, round(side * scale)) for side in image.size)
        image = image.resize(size, Image.LANCZOS)
    return np.array(image, dtype=np.uint8)


def _to_lab(rgb: np.ndarray) -> np.ndarray:
    """CIELAB with lightness 0-100."""
    return cv2.cvtColor(rgb.astype(np.float32) / 255.0, cv2.COLOR_RGB2LAB)


def _height_from_lightness(lightness: np.ndarray) -> np.ndarray:
    """Height 0-1 from lightness, without the uneven light of the photo."""
    long_side = max(lightness.shape)
    detail = lightness - cv2.GaussianBlur(lightness, (0, 0), long_side / 8)
    detail = cv2.GaussianBlur(detail, (0, 0), 0.7)
    low, median, high = np.percentile(detail, (2, 50, 98))
    return np.clip(0.5 + (detail - median) / max(high - low, 10.0), 0.0, 1.0)


def _encode_normal(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Normalise the vectors and store them so that flat is (128, 128, 255)."""
    vectors = np.dstack((x, y, z))
    vectors /= np.maximum(np.linalg.norm(vectors, axis=2, keepdims=True), 1e-6)
    return np.clip(np.rint(vectors * 127.0 + 128.0), 0, 255).astype(np.uint8)


def normal_from_height(height: np.ndarray) -> np.ndarray:
    """Normal map of a height array with values 0-1."""
    height = height.astype(np.float32)
    # A step of 1.0 over 1 % of the long side gives a 45 degree slope.
    # Sobel returns 8 times the change per pixel.
    strength = 0.01 * max(height.shape) / 8.0
    slope_right = cv2.Sobel(height, cv2.CV_32F, 1, 0) * strength
    slope_down = cv2.Sobel(height, cv2.CV_32F, 0, 1) * strength
    return _encode_normal(-slope_right, slope_down, np.ones_like(height))


def scale_normal_map(normal: np.ndarray, strength: float) -> np.ndarray:
    """Multiply x and y by ``strength``. A negative value inverts the relief."""
    vectors = (normal.astype(np.float32) - 128.0) / 127.0
    return _encode_normal(
        vectors[:, :, 0] * strength, vectors[:, :, 1] * strength, vectors[:, :, 2]
    )


def _roughness(lightness: np.ndarray) -> np.ndarray:
    """Busy and dark places are rougher. Values stay in 0.65-1."""
    window = max(3, round(0.01 * max(lightness.shape)) | 1)
    values = lightness.astype(np.float64)
    mean = cv2.blur(values, (window, window))
    variance = cv2.blur(values * values, (window, window)) - mean * mean
    deviation = np.sqrt(np.maximum(variance, 0.0))
    spread = np.clip(deviation / max(np.percentile(deviation, 98), 2.0), 0.0, 1.0)
    roughness = 0.65 + 0.35 * (0.6 * spread + 0.4 * (1.0 - values / 100.0))
    return np.rint(np.clip(roughness, 0.65, 1.0) * 255).astype(np.uint8)


def _merge_close(clusters: list[tuple[np.ndarray, int]]) -> list[tuple[np.ndarray, int]]:
    """Join the closest clusters until all are at least the merge distance apart."""
    while len(clusters) > 1:
        distance, first, second = min(
            (float(np.linalg.norm(clusters[i][0] - clusters[j][0])), i, j)
            for i in range(len(clusters))
            for j in range(i + 1, len(clusters))
        )
        if distance >= _COLOUR_MERGE_DISTANCE:
            break
        centre_a, count_a = clusters[first]
        centre_b, count_b = clusters.pop(second)
        total = count_a + count_b
        clusters[first] = ((centre_a * count_a + centre_b * count_b) / total, total)
    return clusters


def _main_colours(rgb: np.ndarray) -> list[dict]:
    """The main colours with their share of the picture, biggest first."""
    small = Image.fromarray(rgb)
    # Nearest keeps real colours; smoothing would invent mixed ones at edges.
    small.thumbnail((_COLOUR_MAX_SIDE, _COLOUR_MAX_SIDE), Image.NEAREST)
    # N x 1 x 3: OpenCV reads a single N x 3 row as three samples.
    pixels = _to_lab(np.asarray(small)).reshape(-1, 1, 3)

    count = min(_COLOUR_CLUSTERS, len(np.unique(pixels, axis=0)))
    cv2.setRNGSeed(_SEED)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.2)
    _, labels, centres = cv2.kmeans(
        pixels, count, None, criteria, 3, cv2.KMEANS_PP_CENTERS
    )
    sizes = np.bincount(labels.ravel(), minlength=count)
    clusters = _merge_close(
        [(centre, int(size)) for centre, size in zip(centres, sizes) if size]
    )

    colours = []
    for centre, size in sorted(clusters, key=lambda item: item[1], reverse=True):
        lab = centre.reshape(1, 1, 3).astype(np.float32)
        red, green, blue = np.rint(
            np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)[0, 0], 0, 1) * 255
        ).astype(int)
        colours.append(
            {
                "colour": f"#{red:02x}{green:02x}{blue:02x}",
                "share": round(size / len(pixels), 4),
            }
        )
    return colours


def extract_maps(data: bytes) -> MaterialMaps:
    """Make all maps of one photo. Raises ``ValueError`` on a bad image."""
    rgb = _load_rgb(data)
    lightness = _to_lab(rgb)[:, :, 0]
    height = _height_from_lightness(lightness)
    return MaterialMaps(
        basecolor=rgb,
        height=np.rint(height * 255).astype(np.uint8),
        normal=normal_from_height(height),
        roughness=_roughness(lightness),
        colours=_main_colours(rgb),
    )
