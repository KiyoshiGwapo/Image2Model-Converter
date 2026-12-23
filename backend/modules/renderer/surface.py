"""Render a textured surface to a PNG image.

The same camera, lights, tone map and supersampling as ``rasterizer.render``,
but every pixel reads the base colour, roughness and normal map of the
material. The rasteriser only finds which triangle each pixel shows, and where
on it (perspective correct). Then all covered pixels are shaded at once.

Every triangle gets its own three vertices, so tangents do not cancel where
the texture is mirrored.
"""

from __future__ import annotations

import time

import numpy as np
from PIL import Image

from backend.modules.material_maker.geometry import Surface, build_surface
from backend.modules.material_maker.service import load_map, make_material
from backend.modules.material_maker.settings import SurfaceSettings
from backend.modules.renderer import rasterizer
from backend.modules.renderer.service import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    IMAGE_NAME,
    RENDER_NAME,
    SUPERSAMPLE,
    RenderError,
    _check_size,
    _now,
    _write_json,
)
from backend.utils.file_manager import storage_dir, unique_name
from backend.utils.logger import get_logger

logger = get_logger(__name__)

_CHUNK = 1 << 19  # pixels shaded at once, to limit memory
_NOTE = (
    "Rendered on the CPU from the surface triangles and the texture maps. "
    "No shadows and no reflections."
)


def load_surface(upload_id: str, settings: SurfaceSettings) -> Surface:
    """Build the surface of one upload. The material is made first when needed."""
    make_material(upload_id)
    return build_surface(
        settings.shape,
        load_map(upload_id, "height.png"),
        bump=settings.bump,
        repeat=settings.repeat,
        invert=settings.invert,
    )


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


def _sample(texture: np.ndarray, uvs: np.ndarray) -> np.ndarray:
    """Read an H x W (x C) texture bilinearly. v = 1 is the first row."""
    rows, columns = texture.shape[:2]
    x = np.clip(uvs[:, 0] * columns - 0.5, 0.0, columns - 1)
    y = np.clip((1.0 - uvs[:, 1]) * rows - 0.5, 0.0, rows - 1)
    x0, y0 = x.astype(np.int32), y.astype(np.int32)
    x1, y1 = np.minimum(x0 + 1, columns - 1), np.minimum(y0 + 1, rows - 1)
    fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    if texture.ndim == 3:
        fx, fy = fx[:, None], fy[:, None]
    top = texture[y0, x0] * (1.0 - fx) + texture[y0, x1] * fx
    bottom = texture[y1, x0] * (1.0 - fx) + texture[y1, x1] * fx
    return top * (1.0 - fy) + bottom * fy


def _tangents(points: np.ndarray, uvs: np.ndarray, normals: np.ndarray):
    """Directions of u and v on every corner, at right angles to its normal.

    All arrays have one row per triangle and one column per corner.
    """
    edge1, edge2 = points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]
    step1, step2 = uvs[:, 1] - uvs[:, 0], uvs[:, 2] - uvs[:, 0]
    det = step1[:, 0] * step2[:, 1] - step2[:, 0] * step1[:, 1]
    # A triangle without a texture area gets no tangents.
    inverse = np.where(np.abs(det) > 1e-12, 1.0 / np.where(det == 0.0, 1.0, det), 0.0)[:, None]
    along_u = (edge1 * step2[:, 1:] - edge2 * step1[:, 1:]) * inverse
    along_v = (edge2 * step1[:, :1] - edge1 * step2[:, :1]) * inverse

    def flatten(direction: np.ndarray) -> np.ndarray:
        direction = direction[:, None, :]
        return _unit(direction - normals * np.sum(normals * direction, axis=2, keepdims=True))

    return flatten(along_u), flatten(along_v)


def _lit(
    base: np.ndarray,
    normals: np.ndarray,
    view: np.ndarray,
    roughness: np.ndarray,
    metalness: float,
) -> np.ndarray:
    """The light of ``rasterizer._vertex_colours``, with values for each pixel."""
    key_light, fill_light = rasterizer.LIGHT_KEY, rasterizer.LIGHT_FILL
    key = np.clip(normals @ key_light, 0.0, None)
    fill = np.clip(normals @ fill_light, 0.0, None)
    diffuse = 0.72 * key + 0.26 * fill + rasterizer.AMBIENT

    shininess = np.clip(2.0 / np.maximum(roughness, 0.06) ** 2 - 2.0, 4.0, 400.0)
    half_key = np.einsum("ij,ij->i", normals, _unit(key_light + view))
    half_fill = np.einsum("ij,ij->i", normals, _unit(fill_light + view))
    specular = np.clip(half_key, 0.0, None) ** shininess
    specular += 0.3 * np.clip(half_fill, 0.0, None) ** shininess
    specular *= float(np.clip(0.3 + 0.9 * metalness, 0.0, 1.2)) * (1.0 - 0.75 * roughness)

    tint = base * metalness + (1.0 - metalness)
    albedo = base * (1.0 - 0.9 * metalness)
    return albedo * diffuse[:, None] + tint * specular[:, None]


def draw_surface(
    surface: Surface,
    basecolor: np.ndarray,
    normal: np.ndarray,
    roughness: np.ndarray,
    settings: SurfaceSettings,
    *,
    width: int,
    height: int,
    view: str = "default",
    supersample: int = SUPERSAMPLE,
) -> np.ndarray:
    """Draw the surface with its uint8 maps and return an RGB uint8 image."""
    scale = max(1, int(supersample))
    render_width, render_height = width * scale, height * scale

    vertices = surface.vertices.astype(np.float64)
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    centre = (low + high) / 2.0
    radius = float(np.max(np.linalg.norm(vertices - centre, axis=1))) or 1.0
    eye, right, up, forward, focal_x, focal_y = rasterizer._camera(
        centre, radius, view, render_width / render_height
    )
    # Fit the real vertices into 86% of the frame, as ``rasterizer.render`` does.
    probe, _ = rasterizer._project(
        vertices, eye, right, up, forward, focal_x, focal_y, render_width, render_height
    )
    extent = max(
        float(np.abs(probe[:, 0] / (render_width / 2.0) - 1.0).max()),
        float(np.abs(1.0 - probe[:, 1] / (render_height / 2.0)).max()),
        1e-3,
    )
    focal_x *= 0.86 / extent
    focal_y *= 0.86 / extent

    # Keep the triangles that face the camera. The winding decides this: the
    # flat normals of the slab front do not show where the relief turns away.
    faces = surface.faces
    points = vertices[faces]
    face_normals = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    visible = np.einsum("ij,ij->i", face_normals, eye - points[:, 0]) > 0.0
    faces, points = faces[visible], points[visible]

    screen, depth = rasterizer._project(
        points.reshape(-1, 3), eye, right, up, forward, focal_x, focal_y,
        render_width, render_height,
    )
    count = len(faces)
    corners = np.arange(count * 3).reshape(-1, 3)
    # Channels: corner / depth (three values) and the triangle number.
    channels = np.empty((count * 3, 4), dtype=np.float32)
    channels[:, :3] = np.tile(np.eye(3), (count, 1)) / depth[:, None]
    channels[:, 3] = np.repeat(np.arange(count), 3)
    # Like 1 / depth, this is linear on the screen, so the z-buffer is exact.
    z_values = 1.0 - 0.5 * depth.min() / depth

    buffer = np.zeros((render_height, render_width, 4), dtype=np.float32)
    depth_buffer = np.full((render_height, render_width), np.inf, dtype=np.float32)
    rasterizer._rasterise(
        corners, screen, z_values, channels, buffer, depth_buffer, np.ones(count, dtype=bool)
    )

    uvs = surface.uvs.astype(np.float64)[faces]
    normals = _unit(surface.normals.astype(np.float64)[faces])
    tangents, bitangents = _tangents(points, uvs, normals)
    # Per triangle and corner: uv, normal, tangent, bitangent, position.
    attributes = np.concatenate(
        (uvs, normals, tangents, bitangents, points), axis=2
    ).astype(np.float32)

    to_linear = rasterizer._srgb_to_linear(np.arange(256) / 255.0).astype(np.float32)
    base_texture = to_linear[basecolor]
    normal_texture = (normal.astype(np.float32) - 128.0) / 127.0
    rough_texture = roughness.astype(np.float32) / 255.0
    strength = -settings.bump if settings.invert else settings.bump
    eye32 = eye.astype(np.float32)

    colour = rasterizer.background(render_width, render_height)
    flat = colour.reshape(-1, 3)
    data = buffer.reshape(-1, 4)
    pixels = np.flatnonzero(np.isfinite(depth_buffer.ravel()))
    for start in range(0, len(pixels), _CHUNK):
        chosen = pixels[start : start + _CHUNK]
        values = data[chosen]
        weights = values[:, :3] / values[:, :3].sum(axis=1, keepdims=True)
        triangle = np.clip(np.rint(values[:, 3]), 0, count - 1).astype(np.int64)
        here = np.einsum("ij,ijk->ik", weights, attributes[triangle])
        uv, smooth = here[:, :2], _unit(here[:, 2:5])
        tangent, bitangent, position = here[:, 5:8], here[:, 8:11], here[:, 11:14]

        bent = _sample(normal_texture, uv)
        shaded = _unit(
            tangent * (bent[:, :1] * strength)
            + bitangent * (bent[:, 1:2] * strength)
            + smooth * bent[:, 2:]
        )
        flat[chosen] = _lit(
            _sample(base_texture, uv),
            shaded,
            _unit(eye32 - position),
            np.clip(settings.roughness * _sample(rough_texture, uv), 0.0, 1.0),
            settings.metalness,
        )

    # Tone map, then go back to sRGB, then average the supersampled pixels.
    image = rasterizer._linear_to_srgb(colour / (1.0 + colour * 0.72))
    image = np.clip(image, 0.0, 1.0) * 255.0
    image = image.reshape(height, scale, width, scale, 3).mean(axis=(1, 3))
    return np.clip(np.rint(image), 0, 255).astype(np.uint8)


def render_surface(
    upload_id: str,
    settings: SurfaceSettings,
    *,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    view: str = "default",
) -> dict:
    """Render the surface of one upload and save the PNG."""
    _check_size(width, height)
    if view not in rasterizer.VIEWS:
        raise RenderError(f"Unknown view: {view}")

    surface = load_surface(upload_id, settings)
    started = time.perf_counter()
    pixels = draw_surface(
        surface,
        load_map(upload_id, "basecolor.png"),
        load_map(upload_id, "normal.png"),
        load_map(upload_id, "roughness.png"),
        settings,
        width=width,
        height=height,
        view=view,
    )
    duration_ms = int((time.perf_counter() - started) * 1000)

    render_id = unique_name()
    folder = storage_dir("renders") / render_id
    folder.mkdir(parents=True, exist_ok=False)
    Image.fromarray(pixels, mode="RGB").save(folder / IMAGE_NAME, format="PNG", optimize=True)

    metadata = {
        "id": render_id,
        "kind": "material",
        "upload_id": upload_id,
        "model_id": None,
        "created_at": _now(),
        "width": width,
        "height": height,
        "view": view,
        "supersample": SUPERSAMPLE,
        "triangles": len(surface.faces),
        "parts": 1,
        "materials": {},
        "settings": settings.model_dump(),
        "duration_ms": duration_ms,
        "image_url": f"/api/renders/{render_id}/image",
        "note": _NOTE,
    }
    _write_json(folder / RENDER_NAME, metadata)
    logger.info(
        "Rendered the surface of upload %s to %s (%dx%d, %s view, %d ms)",
        upload_id, render_id, width, height, view, duration_ms,
    )
    return metadata
