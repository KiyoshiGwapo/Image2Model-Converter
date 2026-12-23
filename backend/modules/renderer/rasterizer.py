"""A small CPU rasteriser for the generated model parts.

No GPU, browser or external renderer is used. The renderer takes the real
vertices, triangles and normals of every part, puts the model in front of a
perspective camera and shades each pixel with the part colour, roughness and
metalness. A z-buffer hides the surfaces that are behind other surfaces.

The result is an RGB image array. It is a real render of the model, not a copy
of the source image. It has no shadows and no reflections of the room, so it
looks simpler than a path-traced render.
"""

from __future__ import annotations

import math

import numpy as np

# Camera direction from the model to the camera, for every named view.
VIEWS: dict[str, tuple[float, float, float]] = {
    "default": (0.62, 0.5, 0.85),
    "front": (0.0, 0.0, 1.0),
    "back": (0.0, 0.0, -1.0),
    "left": (-1.0, 0.0, 0.0),
    "right": (1.0, 0.0, 0.0),
    "top": (0.0, 1.0, 0.0),
    "bottom": (0.0, -1.0, 0.0),
}

FOV_DEGREES = 30.0
DEFAULT_ROUGHNESS = 0.45
DEFAULT_METALNESS = 0.05
AMBIENT = 0.19

# Key light from above and left, fill light from the right.
LIGHT_KEY = np.array([-0.45, 0.72, 0.68], dtype=np.float32)
LIGHT_KEY /= np.linalg.norm(LIGHT_KEY)
LIGHT_FILL = np.array([0.7, 0.12, 0.36], dtype=np.float32)
LIGHT_FILL /= np.linalg.norm(LIGHT_FILL)


def hex_to_rgb(colour: str) -> np.ndarray:
    """Turn ``#rrggbb`` into three numbers from 0 to 1."""
    text = str(colour or "#c8d0dc").strip().lstrip("#")
    if len(text) != 6:
        text = "c8d0dc"
    try:
        values = [int(text[start : start + 2], 16) / 255.0 for start in (0, 2, 4)]
    except ValueError:
        values = [0.78, 0.81, 0.86]
    return np.array(values, dtype=np.float32)


def _srgb_to_linear(values: np.ndarray) -> np.ndarray:
    return np.where(
        values <= 0.04045,
        values / 12.92,
        ((values + 0.055) / 1.055) ** 2.4,
    )


def _linear_to_srgb(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, 0.0, 1.0)
    return np.where(
        clipped <= 0.0031308,
        clipped * 12.92,
        1.055 * np.power(clipped, 1.0 / 2.4) - 0.055,
    )


def background(width: int, height: int) -> np.ndarray:
    """A quiet vertical gradient, in linear colour."""
    top = np.array([0.055, 0.068, 0.088], dtype=np.float32)
    bottom = np.array([0.012, 0.016, 0.022], dtype=np.float32)
    ramp = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    rows = top[None, :] * (1.0 - ramp) + bottom[None, :] * ramp
    return np.repeat(rows, width, axis=1)


def _camera(centre: np.ndarray, radius: float, view: str, aspect: float):
    """Return the camera eye and its right, up and forward vectors."""
    direction = np.array(VIEWS.get(view, VIEWS["default"]), dtype=np.float64)
    direction /= np.linalg.norm(direction)
    up = np.array([0.0, 1.0, 0.0]) if abs(direction[1]) < 0.95 else np.array([0.0, 0.0, 1.0])
    right = np.cross(up, direction)
    right /= np.linalg.norm(right)
    true_up = np.cross(direction, right)

    half_fov = math.radians(FOV_DEGREES) / 2.0
    distance = radius / math.sin(half_fov) * 1.06
    eye = centre + direction * distance
    focal = 1.0 / math.tan(half_fov)
    # `focal` is for the shorter image side, so the model fits a wide image too.
    if aspect >= 1.0:
        focal_x, focal_y = focal / aspect, focal
    else:
        focal_x, focal_y = focal, focal * aspect
    # `forward` points from the camera into the scene, so depth is positive.
    return eye, right, true_up, -direction, focal_x, focal_y


def _project(
    vertices: np.ndarray,
    eye: np.ndarray,
    right: np.ndarray,
    up: np.ndarray,
    forward: np.ndarray,
    focal_x: float,
    focal_y: float,
    width: int,
    height: int,
):
    """Project world points to screen pixels and camera depth."""
    offset = vertices.astype(np.float64) - eye
    camera_x = offset @ right
    camera_y = offset @ up
    depth = offset @ forward
    safe_depth = np.maximum(depth, 1e-4)
    ndc_x = focal_x * camera_x / safe_depth
    ndc_y = focal_y * camera_y / safe_depth
    screen_x = (ndc_x + 1.0) * 0.5 * width
    screen_y = (1.0 - ndc_y) * 0.5 * height
    return np.stack([screen_x, screen_y], axis=1), depth


def _vertex_colours(
    vertices: np.ndarray,
    normals: np.ndarray,
    eye: np.ndarray,
    material: dict,
) -> np.ndarray:
    """Shade every vertex, in linear RGB, with the material values."""
    base = _srgb_to_linear(hex_to_rgb(material.get("colour", "#c8d0dc")))
    roughness = float(np.clip(material.get("roughness", DEFAULT_ROUGHNESS), 0.0, 1.0))
    metalness = float(np.clip(material.get("metalness", DEFAULT_METALNESS), 0.0, 1.0))

    normals = normals.astype(np.float32)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.maximum(lengths, 1e-6)

    view = eye.astype(np.float32) - vertices.astype(np.float32)
    view /= np.maximum(np.linalg.norm(view, axis=1, keepdims=True), 1e-6)

    key = np.clip(normals @ LIGHT_KEY, 0.0, None)
    fill = np.clip(normals @ LIGHT_FILL, 0.0, None)
    diffuse = 0.72 * key + 0.26 * fill + AMBIENT

    half_key = LIGHT_KEY + view
    half_key /= np.maximum(np.linalg.norm(half_key, axis=1, keepdims=True), 1e-6)
    half_fill = LIGHT_FILL + view
    half_fill /= np.maximum(np.linalg.norm(half_fill, axis=1, keepdims=True), 1e-6)

    shininess = float(np.clip(2.0 / max(roughness, 0.06) ** 2 - 2.0, 4.0, 400.0))
    half_dot = np.einsum("ij,ij->i", normals, half_key)
    half_fill_dot = np.einsum("ij,ij->i", normals, half_fill)
    specular = np.clip(half_dot, 0.0, None) ** shininess
    specular += 0.3 * np.clip(half_fill_dot, 0.0, None) ** shininess
    specular *= float(np.clip(0.3 + 0.9 * metalness, 0.0, 1.2)) * (1.0 - 0.75 * roughness)

    tint = base * metalness + (1.0 - metalness)
    albedo = base * (1.0 - 0.9 * metalness)
    linear = albedo[None, :] * diffuse[:, None] + tint[None, :] * specular[:, None]
    return linear.astype(np.float32)


def _rasterise(
    triangles: np.ndarray,
    screen: np.ndarray,
    depth: np.ndarray,
    colours: np.ndarray,
    colour_buffer: np.ndarray,
    depth_buffer: np.ndarray,
    visible: np.ndarray,
) -> None:
    """Fill the visible triangles with a z-buffer."""
    height, width = depth_buffer.shape
    for tri in triangles[visible]:
        points = screen[tri]
        z_values = depth[tri]
        if np.any(z_values <= 0.0):
            continue

        min_x = max(int(np.floor(points[:, 0].min())), 0)
        max_x = min(int(np.ceil(points[:, 0].max())), width - 1)
        min_y = max(int(np.floor(points[:, 1].min())), 0)
        max_y = min(int(np.ceil(points[:, 1].max())), height - 1)
        if min_x > max_x or min_y > max_y:
            continue

        (x0, y0), (x1, y1), (x2, y2) = points
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue

        grid_x, grid_y = np.meshgrid(
            np.arange(min_x, max_x + 1, dtype=np.float32) + 0.5,
            np.arange(min_y, max_y + 1, dtype=np.float32) + 0.5,
        )
        w0 = ((x1 - grid_x) * (y2 - grid_y) - (x2 - grid_x) * (y1 - grid_y)) / area
        w1 = ((x2 - grid_x) * (y0 - grid_y) - (x0 - grid_x) * (y2 - grid_y)) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not inside.any():
            continue

        pixel_depth = w0 * z_values[0] + w1 * z_values[1] + w2 * z_values[2]
        window = depth_buffer[min_y : max_y + 1, min_x : max_x + 1]
        nearer = inside & (pixel_depth > 0.0) & (pixel_depth < window)
        if not nearer.any():
            continue

        pixel_colour = (
            w0[..., None] * colours[tri[0]]
            + w1[..., None] * colours[tri[1]]
            + w2[..., None] * colours[tri[2]]
        )
        target = colour_buffer[min_y : max_y + 1, min_x : max_x + 1]
        target[nearer] = pixel_colour[nearer]
        window[nearer] = pixel_depth[nearer]


def render(
    parts: list[dict],
    *,
    width: int,
    height: int,
    view: str = "default",
    supersample: int = 2,
) -> np.ndarray:
    """Render the parts and return an RGB image with values from 0 to 255.

    Each part is a dict with ``vertices`` (N x 3), ``faces`` (M x 3),
    ``normals`` (N x 3) and ``material`` (colour, roughness, metalness).
    """
    scale = max(1, int(supersample))
    render_width = width * scale
    render_height = height * scale

    all_vertices = np.concatenate(
        [np.asarray(part["vertices"], dtype=np.float32) for part in parts]
    )
    low = all_vertices.min(axis=0)
    high = all_vertices.max(axis=0)
    centre = (low + high) / 2.0
    radius = float(np.max(np.linalg.norm(all_vertices - centre, axis=1)))
    if radius <= 0.0:
        radius = 1.0

    aspect = render_width / max(render_height, 1)
    eye, right, up, forward, focal_x, focal_y = _camera(centre, radius, view, aspect)

    # The bounding sphere is larger than a flat model, so fit the real
    # vertices: project once, then adjust the lens to fill 86% of the frame.
    probe, _ = _project(
        all_vertices, eye, right, up, forward, focal_x, focal_y, render_width, render_height
    )
    ndc_x = probe[:, 0] / (render_width / 2.0) - 1.0
    ndc_y = 1.0 - probe[:, 1] / (render_height / 2.0)
    extent = max(float(np.abs(ndc_x).max()), float(np.abs(ndc_y).max()), 1e-3)
    fit = 0.86 / extent
    focal_x *= fit
    focal_y *= fit

    colour_buffer = background(render_width, render_height)
    depth_buffer = np.full((render_height, render_width), np.inf, dtype=np.float32)

    for part in parts:
        vertices = np.asarray(part["vertices"], dtype=np.float32)
        faces = np.asarray(part["faces"], dtype=np.int32)
        normals = np.asarray(part["normals"], dtype=np.float32)
        if not faces.size:
            continue

        screen, depth = _project(
            vertices, eye, right, up, forward, focal_x, focal_y, render_width, render_height
        )
        colours = _vertex_colours(vertices, normals, eye, part.get("material") or {})

        # Keep the triangles that face the camera, so inner faces stay hidden.
        centroids = vertices[faces].mean(axis=1)
        face_normals = normals[faces].mean(axis=1)
        facing = np.einsum("ij,ij->i", face_normals, eye - centroids)
        visible = facing > 0.0

        _rasterise(
            faces,
            screen,
            depth,
            colours,
            colour_buffer,
            depth_buffer,
            visible,
        )

    # Tone map, then go back to sRGB, then average the supersampled pixels.
    toned = colour_buffer / (1.0 + colour_buffer * 0.72)
    image = _linear_to_srgb(toned)
    image = np.clip(image, 0.0, 1.0) * 255.0
    image = image.reshape(height, scale, width, scale, 3).mean(axis=(1, 3))
    return np.clip(np.rint(image), 0, 255).astype(np.uint8)
