"""Textured surface geometry: slab, sphere and cube."""

from __future__ import annotations

import numpy as np
import pytest
import trimesh

from backend.modules.material_maker.geometry import (
    CUBE_SIZE,
    SLAB_THICKNESS,
    SPHERE_RADIUS,
    build_surface,
    fold,
)

SHAPES = ("slab", "sphere", "cube")


def bumpy(rows: int = 100, columns: int = 160) -> np.ndarray:
    """A smooth height map with hills, as uint8."""
    y, x = np.mgrid[0:rows, 0:columns]
    values = 0.5 + 0.5 * np.sin(x / 9.0) * np.cos(y / 7.0)
    return np.round(values * 255).astype(np.uint8)


def noise(rows: int = 60, columns: int = 90) -> np.ndarray:
    return np.random.default_rng(1).integers(0, 256, (rows, columns), dtype=np.uint8)


def assert_closed(surface) -> None:
    mesh = trimesh.Trimesh(surface.vertices, surface.faces, process=False)
    mesh.merge_vertices(merge_tex=True, merge_norm=True)
    assert mesh.is_watertight
    assert mesh.volume > 0

    corners = surface.vertices[surface.faces].astype(np.float64)
    face = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(face, axis=1)
    assert length.min() > 0.0, "zero-area triangle"
    face /= length[:, None]
    dots = np.einsum("ijk,ik->ij", surface.normals[surface.faces], face)
    assert dots.mean() > 0.8


def front_of(surface) -> np.ndarray:
    """Mask of the slab's front vertices."""
    return surface.normals[:, 2] > 0.5


def test_fold_is_a_triangle_wave():
    assert fold(np.array([0.0, 0.5, 1.0, 1.5, 2.0, 3.0])).tolist() == [0.0, 0.5, 1.0, 0.5, 0.0, 1.0]


@pytest.mark.parametrize("repeat", [1, 3])
@pytest.mark.parametrize("shape", SHAPES)
def test_surfaces_are_closed_and_point_outwards(shape, repeat):
    surface = build_surface(shape, bumpy(), bump=1.0, repeat=repeat)
    assert surface.shape == shape
    assert surface.vertices.dtype == np.float32 and surface.normals.dtype == np.float32
    assert surface.uvs.dtype == np.float32 and surface.faces.dtype == np.int32
    assert len(surface.vertices) == len(surface.normals) == len(surface.uvs)
    assert np.allclose(np.linalg.norm(surface.normals, axis=1), 1.0, atol=1e-5)
    assert len(np.unique(surface.faces)) == len(surface.vertices)
    assert_closed(surface)


def test_sphere_and_cube_sizes():
    sphere = build_surface("sphere", noise(), bump=1.0, repeat=2)
    assert np.allclose(np.linalg.norm(sphere.vertices, axis=1), SPHERE_RADIUS, atol=1e-5)
    cube = build_surface("cube", noise(), bump=1.0, repeat=2)
    assert cube.size == pytest.approx([CUBE_SIZE] * 3, abs=1e-4)


@pytest.mark.parametrize("repeat", range(1, 7))
@pytest.mark.parametrize("shape", SHAPES)
def test_uvs_stay_in_range_and_folds_sit_on_vertices(shape, repeat):
    for height in (bumpy(), bumpy(2000, 50), bumpy(50, 2000)):
        surface = build_surface(shape, height, bump=1.0, repeat=repeat)
        assert surface.uvs.min() >= 0.0
        assert surface.uvs.max() <= 1.0

    surface = build_surface(shape, bumpy(), bump=1.0, repeat=repeat)
    if shape == "slab":
        front = front_of(surface)
        points, uvs = surface.vertices[front], surface.uvs[front]
        row = uvs[points[:, 1] == points[:, 1].min()]
        u = row[np.argsort(points[points[:, 1] == points[:, 1].min(), 0]), 0]
        assert int(np.isin(u, (0.0, 1.0)).sum()) == repeat + 1

    # No triangle crosses a fold: along an edge, a UV step stays small.
    corners = surface.uvs[surface.faces]
    limit = 0.5 if shape == "slab" else 1.0
    steps = np.abs(corners - np.roll(corners, 1, axis=1))
    if shape == "slab":
        front_faces = front_of(surface)[surface.faces].all(axis=1)
        assert steps[front_faces].max() <= limit
    else:
        assert steps.max() <= limit


def test_uv_orientation():
    surface = build_surface("slab", bumpy(), bump=0.5, repeat=1)
    front = front_of(surface)
    points, uvs = surface.vertices[front], surface.uvs[front]
    top_left = np.argmin(points[:, 0] - points[:, 1])
    bottom_right = np.argmax(points[:, 0] - points[:, 1])
    assert uvs[top_left].tolist() == [0.0, 1.0]
    assert uvs[bottom_right].tolist() == [1.0, 0.0]


def test_height_first_row_is_the_top():
    height = np.zeros((40, 60), dtype=np.uint8)
    height[:20] = 255
    surface = build_surface("slab", height, bump=1.0, repeat=1)
    points = surface.vertices[front_of(surface)]
    assert points[points[:, 1] > 0.3, 2].min() > points[points[:, 1] < -0.3, 2].max()


def test_bump_moves_the_front_only():
    height = noise()
    flat = build_surface("slab", height, bump=0.0, repeat=1)
    assert np.allclose(flat.vertices[front_of(flat), 2], SLAB_THICKNESS)

    raised = build_surface("slab", height, bump=1.0, repeat=1)
    z = raised.vertices[front_of(raised), 2]
    assert z.max() - z.min() == pytest.approx(0.12, abs=0.02)
    assert z.min() >= SLAB_THICKNESS - 1e-6
    assert np.all(raised.vertices[raised.normals[:, 2] < -0.5, 2] == 0.0)
    assert raised.vertices[:, 2].min() == 0.0
    assert np.all(raised.normals[front_of(raised)] == (0.0, 0.0, 1.0))


def test_invert_swaps_high_and_low():
    height = np.zeros((40, 60), dtype=np.uint8)
    height[:, 30:] = 255

    def side_means(invert: bool) -> tuple[float, float]:
        surface = build_surface("slab", height, bump=1.0, repeat=1, invert=invert)
        points = surface.vertices[front_of(surface)]
        return points[points[:, 0] < -0.3, 2].mean(), points[points[:, 0] > 0.3, 2].mean()

    left, right = side_means(False)
    assert right > left + 0.1
    left, right = side_means(True)
    assert left > right + 0.1


def test_slab_keeps_photo_proportions():
    surface = build_surface("slab", bumpy(500, 1000), bump=0.5, repeat=1)
    assert surface.size[0] == pytest.approx(2.4, abs=1e-4)
    assert surface.size[1] == pytest.approx(1.2, abs=1e-4)

    for rows, columns in ((50, 2000), (2000, 50)):
        for repeat in (1, 3, 6):
            thin = build_surface("slab", bumpy(rows, columns), bump=1.0, repeat=repeat)
            width, high, depth = thin.size
            assert max(width, high) == pytest.approx(2.4, abs=1e-4)
            assert width / high == pytest.approx(columns / rows, rel=1e-3)
            assert depth < min(width, high)
            assert_closed(thin)


def test_unknown_shape_is_rejected():
    with pytest.raises(ValueError):
        build_surface("cone", noise(), bump=0.5, repeat=1)


@pytest.mark.parametrize("shape", SHAPES)
def test_same_input_gives_same_mesh(shape):
    first = build_surface(shape, noise(), bump=0.7, repeat=2)
    second = build_surface(shape, noise(), bump=0.7, repeat=2)
    for name in ("vertices", "normals", "uvs", "faces"):
        assert np.array_equal(getattr(first, name), getattr(second, name))
