"""Build textured surfaces: a standing slab, a sphere and a cube.

The texture repeats mirrored (0 -> 1 -> 0), and the repeat is stored in the
UVs, so UVs stay in 0..1 and there are no visible seams. A grid line sits on
every fold. The UV origin is at the bottom-left, and all faces wind outwards.

Only the slab is displaced by the height map. Its normals stay flat, because
the relief is shaded with the normal map.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SLAB_SIZE = 2.4  # the longer side of the slab
SLAB_THICKNESS = 0.24
RELIEF = 0.12  # the highest bump, at bump 1
SPHERE_RADIUS = 1.1
CUBE_SIZE = 1.7
GRID = 128  # cells on the longer side of the slab

# The smallest number of cells around and from pole to pole of the sphere.
SPHERE_LONGITUDES = 64
SPHERE_LATITUDES = 32

# Outward normal, right and up of every cube face. right x up = normal.
CUBE_FACES = (
    ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
    ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
    ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
    ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
)


@dataclass
class Surface:
    """One textured mesh."""

    shape: str
    vertices: np.ndarray  # (N, 3) float32
    normals: np.ndarray  # (N, 3) float32
    uvs: np.ndarray  # (N, 2) float32
    faces: np.ndarray  # (M, 3) int32

    @property
    def size(self) -> list[float]:
        """Width, height and depth of the mesh."""
        span = self.vertices.max(axis=0) - self.vertices.min(axis=0)
        return [round(float(value), 4) for value in span]


def fold(values: np.ndarray) -> np.ndarray:
    """Triangle wave: 0->0, 1->1, 2->0, 3->1."""
    return 1.0 - np.abs(np.mod(values, 2.0) - 1.0)


def _round_up(value: int, step: int) -> int:
    """Return the first multiple of ``step`` that is at least ``value``."""
    return -(-value // step) * step


def _grid_faces(rows: int, columns: int) -> np.ndarray:
    """Return two triangles for every cell of a grid of vertices.

    The vertices are stored row by row. The faces point towards
    "column direction x row direction".
    """
    index = np.arange((rows + 1) * (columns + 1)).reshape(rows + 1, columns + 1)
    a = index[:-1, :-1].ravel()
    b = index[:-1, 1:].ravel()
    c = index[1:, 1:].ravel()
    d = index[1:, :-1].ravel()
    return np.concatenate((np.column_stack((a, b, c)), np.column_stack((a, c, d))))


def _join(shape: str, parts: list[tuple[np.ndarray, ...]]) -> Surface:
    """Combine (vertices, normals, uvs, faces) parts into one surface."""
    vertices, normals, uvs, faces = zip(*parts)
    starts = np.cumsum([0] + [len(part) for part in vertices[:-1]])
    return Surface(
        shape=shape,
        vertices=np.concatenate(vertices).astype(np.float32),
        normals=np.concatenate(normals).astype(np.float32),
        uvs=np.concatenate(uvs).astype(np.float32),
        faces=np.concatenate([part + start for part, start in zip(faces, starts)]).astype(np.int32),
    )


def _sample(height: np.ndarray, uvs: np.ndarray) -> np.ndarray:
    """Read the height map (first row is the top) bilinearly at the UVs, 0..1."""
    values = np.asarray(height, dtype=np.float64)
    if np.issubdtype(np.asarray(height).dtype, np.integer):
        values = values / 255.0
    rows, columns = values.shape
    x = np.clip(uvs[..., 0] * columns - 0.5, 0.0, columns - 1)
    y = np.clip((1.0 - uvs[..., 1]) * rows - 0.5, 0.0, rows - 1)
    x0, y0 = x.astype(np.int64), y.astype(np.int64)
    x1, y1 = np.minimum(x0 + 1, columns - 1), np.minimum(y0 + 1, rows - 1)
    fx, fy = x - x0, y - y0
    top = values[y0, x0] * (1.0 - fx) + values[y0, x1] * fx
    bottom = values[y1, x0] * (1.0 - fx) + values[y1, x1] * fx
    return top * (1.0 - fy) + bottom * fy


def _slab(height: np.ndarray, bump: float, repeat: int, invert: bool) -> Surface:
    """A standing slab that faces +z, with its back at z = 0."""
    map_rows, map_columns = height.shape
    long_side = max(map_rows, map_columns)
    width = SLAB_SIZE * map_columns / long_side
    tall = SLAB_SIZE * map_rows / long_side
    # A very narrow slab is made thinner, with less relief.
    thickness = min(SLAB_THICKNESS, min(width, tall) / 2.0)
    relief = RELIEF * thickness / SLAB_THICKNESS

    long_cells = _round_up(GRID, repeat)
    short_cells = -(-GRID * min(map_rows, map_columns) // long_side)
    short_cells = _round_up(max(short_cells, 4, repeat), repeat)
    nx, ny = (long_cells, short_cells) if map_columns >= map_rows else (short_cells, long_cells)

    # Position in texture tiles: whole numbers are folds.
    s, t = np.meshgrid(np.arange(nx + 1) * repeat / nx, np.arange(ny + 1) * repeat / ny)
    front_uvs = fold(np.stack((s, t), axis=-1))
    levels = _sample(height, front_uvs)
    if invert:
        levels = 1.0 - levels
    x, y = np.meshgrid(
        (np.arange(nx + 1) / nx - 0.5) * width,
        (np.arange(ny + 1) / ny - 0.5) * tall,
    )
    front = np.stack((x, y, thickness + bump * relief * levels), axis=-1)
    back = np.stack((x, y, np.zeros_like(x)), axis=-1)

    faces = _grid_faces(ny, nx)
    count = front[..., 0].size
    parts = [
        (front.reshape(-1, 3), np.tile((0.0, 0.0, 1.0), (count, 1)), front_uvs.reshape(-1, 2), faces),
        (back.reshape(-1, 3), np.tile((0.0, 0.0, -1.0), (count, 1)), front_uvs.reshape(-1, 2), faces[:, ::-1]),
    ]

    # The four sides, walking counter-clockwise around the front. Each one
    # names its border, its outward normal, the axis of the texture that runs
    # inwards, the direction of "inwards" and the slab size on that axis.
    everything = slice(None)
    sides = (
        ((0, everything), (0.0, -1.0, 0.0), 1, 1.0, tall),
        ((everything, nx), (1.0, 0.0, 0.0), 0, -1.0, width),
        ((ny, slice(None, None, -1)), (0.0, 1.0, 0.0), 1, -1.0, tall),
        ((slice(None, None, -1), 0), (-1.0, 0.0, 0.0), 0, 1.0, width),
    )
    tiles = np.stack((s, t), axis=-1)
    for border, normal, axis, inwards, extent in sides:
        edge_front, edge_back = front[border], back[border]
        # The texture goes on from the edge, mirrored. At most one tile, so
        # no fold lies inside a side triangle.
        inner = tiles[border].copy()
        inner[:, axis] += inwards * np.minimum(edge_front[:, 2] * repeat / extent, 1.0)
        along = len(edge_front) - 1
        parts.append(
            (
                np.concatenate((edge_back, edge_front)),
                np.tile(normal, (2 * (along + 1), 1)),
                np.concatenate((fold(inner), fold(tiles[border]))),
                _grid_faces(1, along),
            )
        )

    return _join("slab", parts)


def _sphere(repeat: int) -> Surface:
    """A sphere. The front half shows the texture ``repeat`` times across."""
    columns = _round_up(SPHERE_LONGITUDES, 2 * repeat)
    rows = _round_up(SPHERE_LATITUDES, repeat)

    def ring(steps: np.ndarray, latitude_steps: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Unit directions and UVs for the rings at the given latitude steps."""
        step, level = np.meshgrid(steps, latitude_steps)
        # Longitude 0 faces +z; the grid starts on the left, at -90 degrees.
        longitude = 2.0 * np.pi * np.mod(step, columns) / columns - np.pi / 2.0
        latitude = np.pi * level / rows - np.pi / 2.0
        radius = np.where((level == 0) | (level == rows), 0.0, np.cos(latitude))
        directions = np.stack(
            (radius * np.sin(longitude), np.sin(latitude), radius * np.cos(longitude)), axis=-1
        )
        uvs = np.stack((fold(step * 2 * repeat / columns), fold(level * repeat / rows)), axis=-1)
        return directions.reshape(-1, 3), uvs.reshape(-1, 2)

    # A pole has one vertex per triangle, in the middle of its column.
    south = ring(np.arange(columns) + 0.5, np.array([0]))
    middle = ring(np.arange(columns + 1), np.arange(1, rows))
    north = ring(np.arange(columns) + 0.5, np.array([rows]))
    directions = np.concatenate((south[0], middle[0], north[0]))
    uvs = np.concatenate((south[1], middle[1], north[1]))

    first = columns + np.arange(columns)  # lowest ring
    last = first + (rows - 2) * (columns + 1)  # highest ring
    top = columns + (rows - 1) * (columns + 1) + np.arange(columns)
    faces = np.concatenate(
        (
            np.column_stack((np.arange(columns), first + 1, first)),
            _grid_faces(rows - 2, columns) + columns,
            np.column_stack((last, last + 1, top)),
        )
    )
    return _join("sphere", [(directions * SPHERE_RADIUS, directions, uvs, faces)])


def _cube(repeat: int) -> Surface:
    """A cube with the texture ``repeat`` times across every face."""
    steps = np.arange(repeat + 1)
    column, row = (values.ravel() for values in np.meshgrid(steps, steps))
    # -1..1, exactly symmetric, so the edges of two faces match.
    a = (2 * column - repeat) / repeat
    b = (2 * row - repeat) / repeat
    uvs = fold(np.column_stack((column, row)).astype(np.float64))
    faces = _grid_faces(repeat, repeat)

    parts = []
    for normal, right, up in CUBE_FACES:
        points = np.asarray(normal) + np.outer(a, right) + np.outer(b, up)
        parts.append((points * CUBE_SIZE / 2.0, np.tile(normal, (len(a), 1)), uvs, faces))
    return _join("cube", parts)


def build_surface(
    shape: str,
    height: np.ndarray,
    *,
    bump: float,
    repeat: int,
    invert: bool = False,
) -> Surface:
    """Build one surface. ``height`` is the 2D height map, bright is high.

    The height map sets the proportions and the relief of the slab. Sphere and
    cube are not displaced.
    """
    if shape == "slab":
        return _slab(height, float(bump), int(repeat), invert)
    if shape == "sphere":
        return _sphere(int(repeat))
    if shape == "cube":
        return _cube(int(repeat))
    raise ValueError(f"Unknown surface shape: {shape!r}")
