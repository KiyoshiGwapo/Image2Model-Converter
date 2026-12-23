"""Export a textured surface to GLB, GLTF, OBJ, STL, PNG and ZIP files.

The folder and record are the same as for a model export. GLB and GLTF hold the
textures inside. OBJ needs ``model.mtl`` and the PNG files, so ``model.zip``
holds everything. STL keeps only the shape.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import zipfile
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

from backend.modules.exporter.service import EXPORT_NAME, ExportError, _now
from backend.modules.material_maker.geometry import Surface
from backend.modules.material_maker.maps import scale_normal_map
from backend.modules.material_maker.service import _write_json, load_map
from backend.modules.material_maker.settings import SurfaceSettings
from backend.modules.renderer.surface import load_surface
from backend.utils.file_manager import storage_dir, unique_name
from backend.utils.logger import get_logger

logger = get_logger(__name__)

_NOTE = (
    "STL keeps the shape only. OBJ needs model.mtl and the PNG files, "
    "so use the ZIP file for OBJ."
)


def _gltf_scene(
    surface: Surface, maps: dict[str, np.ndarray], settings: SurfaceSettings
) -> tuple[trimesh.Trimesh, trimesh.Scene]:
    """The mesh with its PBR textures. Trimesh flips v for glTF by itself."""
    roughness = maps["roughness"]
    full = np.full_like(roughness, 255)
    material = trimesh.visual.material.PBRMaterial(
        name="surface",
        baseColorTexture=Image.fromarray(maps["basecolor"]),
        normalTexture=Image.fromarray(maps["normal"]),
        # glTF reads roughness from green and metalness from blue.
        metallicRoughnessTexture=Image.fromarray(np.dstack((full, roughness, full))),
        roughnessFactor=settings.roughness,
        metallicFactor=settings.metalness,
    )
    mesh = trimesh.Trimesh(
        vertices=surface.vertices,
        faces=surface.faces,
        vertex_normals=surface.normals,
        visual=trimesh.visual.TextureVisuals(uv=surface.uvs, material=material),
        process=False,
    )
    scene = trimesh.Scene()
    scene.add_geometry(mesh, node_name="surface", geom_name="surface")
    return mesh, scene


def _obj_text(surface: Surface) -> str:
    """One OBJ object with positions, UVs and normals."""
    out = io.StringIO()
    out.write("# Image3D Studio export\nmtllib model.mtl\n\no surface\nusemtl surface\n")
    for label, values in (("v", surface.vertices), ("vt", surface.uvs), ("vn", surface.normals)):
        np.savetxt(out, values, fmt=label + " %.6f" * values.shape[1])
    # Position, UV and normal share one number, counted from 1.
    np.savetxt(out, np.repeat(surface.faces + 1, 3, axis=1), fmt="f" + " %d/%d/%d" * 3)
    return out.getvalue()


def _mtl_text(settings: SurfaceSettings) -> str:
    shininess = max(1, int((1.0 - settings.roughness) ** 2 * 1000))
    return "\n".join(
        (
            "# Image3D Studio materials",
            "",
            "newmtl surface",
            "Ka 1.000000 1.000000 1.000000",
            "Kd 1.000000 1.000000 1.000000",
            "Ks 0.050000 0.050000 0.050000",
            f"Ns {shininess}",
            "d 1.000000",
            "illum 2",
            "map_Kd basecolor.png",
            "norm normal.png",
            "map_Pr roughness.png",
            f"Pr {settings.roughness:.3f}",
            f"Pm {settings.metalness:.3f}",
            "",
        )
    )


def _write_files(
    folder: Path, surface: Surface, maps: dict[str, np.ndarray], settings: SurfaceSettings
) -> list[str]:
    """Write every export file and return the names in order."""
    mesh, scene = _gltf_scene(surface, maps, settings)
    (folder / "model.glb").write_bytes(scene.export(file_type="glb", include_normals=True))
    gltf = trimesh.exchange.gltf.export_gltf(scene, include_normals=True, embed_buffers=True)
    if "model.gltf" not in gltf:
        raise ExportError("The GLTF file could not be written.")
    (folder / "model.gltf").write_bytes(gltf["model.gltf"])
    (folder / "model.obj").write_text(_obj_text(surface), encoding="utf-8")
    (folder / "model.mtl").write_text(_mtl_text(settings), encoding="utf-8")
    (folder / "model.stl").write_bytes(mesh.export(file_type="stl"))

    names = ["model.glb", "model.gltf", "model.obj", "model.mtl", "model.stl"]
    for key, pixels in maps.items():
        Image.fromarray(pixels).save(folder / f"{key}.png")
        names.append(f"{key}.png")

    with zipfile.ZipFile(folder / "model.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.write(folder / name, name)
    return [*names, "model.zip"]


def export_surface(upload_id: str, settings: SurfaceSettings) -> dict:
    """Write the surface of one upload to the export folder."""
    surface = load_surface(upload_id, settings)
    maps = {
        key: load_map(upload_id, f"{key}.png")
        for key in ("basecolor", "normal", "roughness", "height")
    }
    strength = -settings.bump if settings.invert else settings.bump
    maps["normal"] = scale_normal_map(maps["normal"], strength)
    if settings.invert:
        maps["height"] = 255 - maps["height"]

    export_id = unique_name()
    folder = storage_dir("exports") / export_id
    folder.mkdir(parents=True, exist_ok=False)
    try:
        names = _write_files(folder, surface, maps, settings)
        files = [
            {
                "name": name,
                "format": name.rsplit(".", 1)[1],
                "bytes": (folder / name).stat().st_size,
                "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest(),
                "download_url": f"/api/exports/{export_id}/files/{name}",
            }
            for name in names
        ]
        metadata = {
            "id": export_id,
            "kind": "material",
            "upload_id": upload_id,
            "model_id": None,
            "created_at": _now(),
            "formats": list(dict.fromkeys(item["format"] for item in files)),
            "files": files,
            "parts": 1,
            "triangles": len(surface.faces),
            "materials": {},
            "settings": settings.model_dump(),
            "note": _NOTE,
        }
        _write_json(folder / EXPORT_NAME, metadata)
    except Exception:
        # Any failure removes the new folder, so no unlisted export is left behind.
        shutil.rmtree(folder, ignore_errors=True)
        raise

    logger.info(
        "Exported the surface of upload %s to %s (%d files, %d triangles)",
        upload_id, export_id, len(files), metadata["triangles"],
    )
    return metadata
