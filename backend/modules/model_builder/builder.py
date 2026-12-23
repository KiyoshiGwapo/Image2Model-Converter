"""Build 3D meshes from the image analysis.

For every component the mask becomes a solid shell:

* a front surface, lifted by a smooth depth profile, so the shape bulges,
* a flat back surface, and
* a wall around the outline.

The result is a real mesh with vertices, triangles and normals. Nothing is a
picture of a model, and nothing is random: the same analysis and settings
give the same mesh.

A single image cannot show hidden sides, so every model is marked
``estimated: true``. Sizes are relative, not measured.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import trimesh

# The longer side of a finished model, in model units.
MODEL_TARGET_SIZE = 2.4

# Allowed depth factor. 0.35 means "as deep as 35 % of the smaller side".
MIN_DEPTH_FACTOR = 0.05
MAX_DEPTH_FACTOR = 1.5

# Grid resolution of one component, in cells on its longer side.
MIN_RESOLUTION = 24
MAX_RESOLUTION = 160
DEFAULT_RESOLUTION = 64
DEFAULT_DEPTH_FACTOR = 0.35

# How round the front surface is. 0.5 is a dome, 1.0 is a cone.
FRONT_PROFILE_POWER = 0.65


class ModelBuildError(Exception):
    """No mesh could be built from the analysis."""


@dataclass
class PartMesh:
    """One finished part in model space."""

    component_id: str
    name: str
    colour: str
    mean_rgb: list[int]
    vertices: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    watertight: bool


def _vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Return smooth vertex normals, weighted by triangle area.

    This keeps the front surface smooth and needs only NumPy.
    """
    triangles = vertices[faces]
    face_normals = np.cross(
        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    )
    normals = np.zeros_like(vertices, dtype=np.float64)
    for corner in range(3):
        np.add.at(normals, faces[:, corner], face_normals)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    return normals / np.where(lengths > 0.0, lengths, 1.0)


def _crop(mask: np.ndarray) -> tuple[np.ndarray, int, int]:
    """Return the mask cropped to its content, plus the crop offset."""
    rows, columns = np.nonzero(mask)
    if rows.size == 0:
        raise ModelBuildError("A component has an empty mask.")
    y0, y1 = int(rows.min()), int(rows.max())
    x0, x1 = int(columns.min()), int(columns.max())
    return mask[y0 : y1 + 1, x0 : x1 + 1], x0, y0


def _resize_mask(mask: np.ndarray, resolution: int) -> np.ndarray:
    """Shrink the mask to the working grid, and keep its proportions."""
    height, width = mask.shape
    shrink = min(1.0, resolution / max(width, height))
    columns = max(6, int(round(width * shrink)))
    rows = max(6, int(round(height * shrink)))
    resized = cv2.resize(
        mask.astype(np.uint8), (columns, rows), interpolation=cv2.INTER_AREA
    )
    return resized >= 128


def _shell(
    cells: np.ndarray,
    x0: float,
    y0: float,
    cell_w: float,
    cell_h: float,
    depth: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Build the front, back and wall of one shape.

    Coordinates use pixels of the analysed image: x to the right, y up (so a
    larger row is lower), z towards the viewer.
    """
    rows_count, columns_count = cells.shape

    # Pad with one background pixel, so the distance to the outline is always
    # defined, even when the mask fills its whole crop.
    padded = np.zeros((rows_count + 2, columns_count + 2), dtype=np.uint8)
    padded[1:-1, 1:-1] = cells.astype(np.uint8)
    distance = cv2.distanceTransform(padded, cv2.DIST_L2, 5)[1:-1, 1:-1]
    if float(distance.max()) <= 0.0:
        raise ModelBuildError("A component mask is empty after resizing.")

    # Smooth the distance field, so the front is round and has no sharp ridge
    # along the middle of the shape.
    sigma = max(1.0, min(rows_count, columns_count) * 0.1)
    smooth = cv2.GaussianBlur(distance, (0, 0), sigmaX=sigma, sigmaY=sigma)
    smooth *= cells.astype(np.float64)
    peak = float(smooth.max())
    if not np.isfinite(peak) or peak <= 0.0:
        raise ModelBuildError("A component has no usable depth.")
    front_z = np.power(smooth / peak, FRONT_PROFILE_POWER) * depth

    rows, columns = np.nonzero(cells)
    count = rows.size
    if count < 4:
        raise ModelBuildError("A component is too small to build a mesh.")

    index = np.full((rows_count, columns_count), -1, dtype=np.int64)
    index[rows, columns] = np.arange(count, dtype=np.int64)

    xs = x0 + (columns + 0.5) * cell_w
    ys = y0 - (rows + 0.5) * cell_h
    zs = front_z[rows, columns]

    front = np.column_stack((xs, ys, zs))
    back = np.column_stack((xs, ys, np.zeros_like(zs)))
    vertices = np.vstack((front, back))

    faces: list[tuple[int, int, int]] = []
    edges: dict[tuple[int, int], list[tuple[int, int]]] = {}

    for row, column in zip(rows.tolist(), columns.tolist()):
        if row + 1 >= rows_count or column + 1 >= columns_count:
            continue
        if not (
            cells[row, column]
            and cells[row, column + 1]
            and cells[row + 1, column + 1]
            and cells[row + 1, column]
        ):
            continue
        a = int(index[row, column])
        b = int(index[row, column + 1])
        c = int(index[row + 1, column + 1])
        d = int(index[row + 1, column])
        faces.append((a, d, c))
        faces.append((a, c, b))
        faces.append((a + count, c + count, d + count))
        faces.append((a + count, b + count, c + count))
        for start, end in ((a, d), (d, c), (c, b), (b, a)):
            edges.setdefault((min(start, end), max(start, end)), []).append(
                (start, end)
            )

    for owners in edges.values():
        if len(owners) != 1:
            continue  # inner edge, shared by two cells
        start, end = owners[0]
        faces.append((start, count + start, count + end))
        faces.append((start, count + end, end))

    return vertices, np.asarray(faces, dtype=np.int64)


def _part_mesh(
    component: dict,
    mask: np.ndarray,
    depth_factor: float,
    resolution: int,
) -> PartMesh:
    """Build one part from one component mask."""
    cropped, offset_x, offset_y = _crop(mask)
    height, width = cropped.shape
    cells = _resize_mask(cropped, resolution)

    cell_w = width / cells.shape[1]
    cell_h = height / cells.shape[0]
    depth = max(1.0, depth_factor * min(width, height))

    vertices, faces = _shell(
        cells,
        float(offset_x),
        -float(offset_y + height),  # top edge of the crop, with y up
        cell_w,
        cell_h,
        depth,
    )

    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    mesh.merge_vertices()
    mesh_array = np.asarray(mesh.vertices, dtype=np.float64)
    face_array = np.asarray(mesh.faces, dtype=np.int64)

    # Point the faces outward: a closed shell has a positive signed volume.
    triangles = mesh_array[face_array]
    volume = float(
        np.einsum(
            "ij,ij->i",
            triangles[:, 0],
            np.cross(triangles[:, 1], triangles[:, 2]),
        ).sum()
        / 6.0
    )
    if volume < 0.0:
        face_array = face_array[:, [0, 2, 1]]

    return PartMesh(
        component_id=str(component["id"]),
        name=str(component.get("name", component["id"])),
        colour=str(component.get("colour", "#b0b8c4")),
        mean_rgb=[
            int(round(float(value))) for value in component.get("mean_rgb", [176, 184, 196])
        ][:3],
        vertices=mesh_array,
        faces=face_array,
        normals=_vertex_normals(mesh_array, face_array),
        watertight=bool(mesh.is_watertight),
    )


def build_model(
    analysis: dict,
    masks: dict[str, np.ndarray],
    *,
    depth_factor: float = DEFAULT_DEPTH_FACTOR,
    resolution: int = DEFAULT_RESOLUTION,
) -> tuple[list[PartMesh], dict]:
    """Build every part and normalise the model to model units.

    Returns the parts and the model bounds.
    """
    if not analysis.get("components"):
        raise ModelBuildError("The analysis has no components to build.")

    parts: list[PartMesh] = []
    for component in analysis["components"]:
        mask = masks.get(str(component.get("id")))
        if mask is None or not mask.any():
            continue
        try:
            parts.append(
                _part_mesh(component, mask, depth_factor=float(depth_factor), resolution=int(resolution))
            )
        except ModelBuildError:
            continue

    if not parts:
        raise ModelBuildError("No component produced a mesh.")

    stacked = np.vstack([part.vertices for part in parts])
    low = stacked.min(axis=0)
    high = stacked.max(axis=0)
    span = max(float(high[0] - low[0]), float(high[1] - low[1]))
    if span <= 0:
        raise ModelBuildError("The model has no size.")
    scale = MODEL_TARGET_SIZE / span
    centre = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, 0.0])

    for part in parts:
        part.vertices = (part.vertices - centre) * scale

    bounds = {
        "min": np.vstack([part.vertices for part in parts]).min(axis=0),
        "max": np.vstack([part.vertices for part in parts]).max(axis=0),
    }
    report = {
        "min": [round(float(value), 4) for value in bounds["min"]],
        "max": [round(float(value), 4) for value in bounds["max"]],
        "size": [
            round(float(bounds["max"][axis] - bounds["min"][axis]), 4) for axis in range(3)
        ],
    }
    return parts, report
