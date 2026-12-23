"""Turn a saved image into the arrays used by the analysis.

The analysis never changes the uploaded file. It decodes a copy, applies the
EXIF orientation, makes the image smaller when it is big, and hands over:

* an RGB array, with transparent pixels put on white, and
* an alpha array when the image has real transparency.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

# A 768 pixel side is enough to find regions and stays fast on a CPU.
WORK_MAX_SIDE = 768

# Alpha values at or above this are treated as solid.
ALPHA_SOLID = 128


@dataclass
class WorkingImage:
    """One image prepared for analysis. All sizes are in work pixels."""

    rgb: np.ndarray
    alpha: np.ndarray | None
    width: int
    height: int
    original_width: int
    original_height: int
    scale: float


def _to_8_bit_grey(image: Image.Image) -> Image.Image:
    """Scale 16-bit grey to 8 bit. Pillow's own conversion clips at 255."""
    # asarray follows the byte order of the mode (I;16, I;16B, ...).
    values = np.clip(np.asarray(image).astype(np.int64), 0, 65535)
    return Image.fromarray((values >> 8).astype(np.uint8))


def open_image(data: bytes) -> Image.Image:
    """Decode the image bytes. Raises ``ValueError`` on a bad file."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            source.load()
            image = ImageOps.exif_transpose(source)
            if image.mode.startswith("I"):
                return _to_8_bit_grey(image)
            return image.copy()
    except Exception as error:  # Pillow raises many types on bad data
        raise ValueError("The saved image could not be read.") from error


def _shrink(image: Image.Image) -> Image.Image:
    """Make the longer side at most ``WORK_MAX_SIDE`` pixels."""
    width, height = image.size
    scale = min(1.0, WORK_MAX_SIDE / max(width, height))
    if scale >= 1.0:
        return image
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return image.resize(size, Image.LANCZOS)


def prepare(data: bytes) -> WorkingImage:
    """Decode one image and return the arrays used by the analysis."""
    image = open_image(data)
    original_width, original_height = image.size

    has_alpha = image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    )
    image = _shrink(image)

    alpha: np.ndarray | None = None
    if has_alpha:
        image = image.convert("RGBA")
        alpha = np.asarray(image.getchannel("A"), dtype=np.uint8)
        flat = Image.new("RGB", image.size, (255, 255, 255))
        flat.paste(image, mask=image.getchannel("A"))
        rgb = np.asarray(flat, dtype=np.uint8)
        # A fully opaque alpha channel carries no information.
        if int(alpha.min()) >= 250 or float((alpha < ALPHA_SOLID).mean()) < 0.002:
            alpha = None
    else:
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)

    height, width = rgb.shape[:2]
    return WorkingImage(
        rgb=np.ascontiguousarray(rgb),
        alpha=alpha,
        width=width,
        height=height,
        original_width=original_width,
        original_height=original_height,
        scale=width / original_width if original_width else 1.0,
    )
