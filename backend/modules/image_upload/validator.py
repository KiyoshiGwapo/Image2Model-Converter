"""Check an uploaded image before it is saved.

Two checks are used together:

1. The file extension must be .png, .jpg, .jpeg or .webp.
2. The file content must be a real image that Pillow can decode. A renamed
   text file does not pass, because Pillow reports no image format for it.

The real format is the source of truth. If a PNG is named ``photo.jpg`` the
upload is accepted, but the file is saved with a ``.png`` extension and the
metadata records ``extension_mismatch: true``.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass, field

from PIL import Image, UnidentifiedImageError

# Pillow format name -> MIME type. Other formats are not supported.
ALLOWED_FORMATS: dict[str, str] = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
}

ALLOWED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")

# A 25 MB photo is never 20000 pixels wide. These limits stop decompression
# bombs before the image is decoded.
MAX_SIDE = 20000
MAX_PIXELS = 60_000_000

_EXIF_TAGS = {
    271: "make",
    272: "model",
    305: "software",
    306: "datetime",
    274: "orientation",
}


class UploadValidationError(Exception):
    """A rejected upload. ``status_code`` is used by the API route."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class ImageInfo:
    """Facts about a valid image. All values are JSON-safe."""

    format: str
    mime_type: str
    width: int
    height: int
    mode: str
    has_alpha: bool
    is_animated: bool
    extension_mismatch: bool
    exif: dict = field(default_factory=dict)


def _exif_summary(image: Image.Image) -> dict:
    """Return a few readable EXIF values. Never fails on odd files."""
    try:
        exif = image.getexif()
    except Exception:  # pragma: no cover - corrupt EXIF block
        return {}
    if not exif:
        return {}

    summary: dict = {}
    for tag, name in _EXIF_TAGS.items():
        value = exif.get(tag)
        if value not in (None, ""):
            summary[name] = str(value)[:200]
    try:
        if exif.get_ifd(0x8825):
            summary["has_gps"] = True
    except Exception:  # pragma: no cover - corrupt GPS block
        pass
    return summary


def _extension(filename: str) -> str:
    name = filename or ""
    dot = name.rfind(".")
    return name[dot:].lower() if dot >= 0 else ""


def inspect_image(data: bytes, filename: str, max_bytes: int) -> ImageInfo:
    """Validate the bytes and the name. Raises ``UploadValidationError``."""
    if not data:
        raise UploadValidationError("The file is empty.")

    if len(data) > max_bytes:
        limit_mb = max_bytes / (1024 * 1024)
        raise UploadValidationError(
            f"The file is larger than the {limit_mb:g} MB limit.", status_code=413
        )

    extension = _extension(filename)
    if extension not in ALLOWED_EXTENSIONS:
        raise UploadValidationError(
            "Unsupported file type. Use a PNG, JPG or WEBP image."
        )

    try:
        with warnings.catch_warnings():
            # A decompression bomb warning becomes a hard error below.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            probe = Image.open(io.BytesIO(data))
            probe.verify()
    except UnidentifiedImageError as error:
        raise UploadValidationError(
            "The file is not a valid image. It may be renamed or damaged."
        ) from error
    except Image.DecompressionBombError as error:
        raise UploadValidationError("The image is too large to process.") from error
    except Exception as error:  # Pillow raises many error types on bad data
        raise UploadValidationError(
            "The file is not a valid image. It may be renamed or damaged."
        ) from error

    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = (image.format or "").upper()
            width, height = image.size
            mode = image.mode
            bands = image.getbands()
            info = dict(image.info)
            is_animated = int(getattr(image, "n_frames", 1) or 1) > 1
            exif = _exif_summary(image)
    except Exception as error:
        raise UploadValidationError(
            "The image could not be read. It may be damaged."
        ) from error

    if image_format not in ALLOWED_FORMATS:
        raise UploadValidationError(
            "Unsupported image format. Use a PNG, JPG or WEBP image."
        )

    if width < 1 or height < 1:
        raise UploadValidationError("The image has no pixels.")

    if width > MAX_SIDE or height > MAX_SIDE:
        raise UploadValidationError(
            f"The image is too large. The maximum side is {MAX_SIDE} pixels."
        )

    if width * height > MAX_PIXELS:
        raise UploadValidationError(
            "The image has too many pixels. The maximum is 60 megapixels."
        )

    has_alpha = "A" in bands or "transparency" in info

    return ImageInfo(
        format=image_format,
        mime_type=ALLOWED_FORMATS[image_format],
        width=width,
        height=height,
        mode=mode,
        has_alpha=has_alpha,
        is_animated=is_animated,
        extension_mismatch=_canonical_extension(image_format) != _normalise(extension),
        exif=exif,
    )


def _canonical_extension(image_format: str) -> str:
    """Return the extension that belongs to a Pillow format."""
    return {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}[image_format]


def _normalise(extension: str) -> str:
    """Treat .jpeg and .jpg as the same extension."""
    return ".jpg" if extension == ".jpeg" else extension
