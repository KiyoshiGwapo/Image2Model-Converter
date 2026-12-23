"""Export models to GLB, GLTF, OBJ and STL files.

Every export gets its own folder::

    storage/exports/<32 hex id>/export.json
    storage/exports/<32 hex id>/model.glb
    storage/exports/<32 hex id>/model.gltf
    storage/exports/<32 hex id>/model.obj
    storage/exports/<32 hex id>/model.mtl
    storage/exports/<32 hex id>/model.stl

One export writes all four formats with the same material values. GLB and
GLTF keep the colours and the material values. OBJ keeps the colours in the
sidecar ``.mtl`` file. STL keeps only the shape, because the STL format has no
colours.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import trimesh

from backend.modules.model_builder.service import (
    ModelNotFound,
    load_model,
    part_geometry,
)
from backend.utils.file_manager import storage_dir, unique_name
from backend.utils.logger import get_logger

logger = get_logger(__name__)

EXPORT_NAME = "export.json"
EXPORT_ID_RE = re.compile(r"^[0-9a-f]{32}$")
# The model files, and the texture maps of a surface. Group 1 is the extension.
FILE_NAME_RE = re.compile(
    r"^(?:model\.(?=glb|gltf|obj|mtl|stl|zip)|(?:basecolor|normal|roughness|height)\.(?=png))"
    r"(glb|gltf|obj|mtl|stl|zip|png)$"
)
OBJECT_NAME_RE = re.compile(r"[^A-Za-z0-9_-]+")
MEDIA_TYPES = {
    "glb": "model/gltf-binary",
    "gltf": "model/gltf+json",
    "obj": "model/obj",
    "mtl": "text/plain",
    "stl": "model/stl",
    "zip": "application/zip",
    "png": "image/png",
}

DEFAULT_ROUGHNESS = 0.45
DEFAULT_METALNESS = 0.05
DEFAULT_COLOUR = "#c8d0dc"


class ExportNotFound(Exception):
    """The export id or file name is unknown."""


class ExportError(Exception):
    """The export cannot be made."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _folder(export_id: str) -> Path:
    """Return an export folder, or raise ``ExportNotFound``."""
    if not EXPORT_ID_RE.match(export_id or ""):
        raise ExportNotFound(export_id)
    folder = storage_dir("exports") / export_id
    if not folder.is_dir():
        raise ExportNotFound(export_id)
    return folder


def _material(part: dict, values: dict | None) -> dict:
    """One material: the saved edit, or the part defaults."""
    material = values or {}
    colour = str(material.get("colour") or part.get("colour") or DEFAULT_COLOUR)
    if not re.match(r"^#[0-9a-fA-F]{6}$", colour):
        colour = DEFAULT_COLOUR
    try:
        roughness = float(material.get("roughness", DEFAULT_ROUGHNESS))
        metalness = float(material.get("metalness", DEFAULT_METALNESS))
    except (TypeError, ValueError):
        roughness, metalness = DEFAULT_ROUGHNESS, DEFAULT_METALNESS
    return {
        "colour": colour.lower(),
        "roughness": min(1.0, max(0.0, roughness)),
        "metalness": min(1.0, max(0.0, metalness)),
    }


def _rgba(colour: str) -> tuple[int, int, int, int]:
    return (
        int(colour[1:3], 16),
        int(colour[3:5], 16),
        int(colour[5:7], 16),
        255,
    )


def _linear(value: int) -> float:
    """Turn one sRGB channel into the linear value that glTF expects."""
    channel = value / 255.0
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _linear_rgba(colour: str) -> list[float]:
    red, green, blue, _ = _rgba(colour)
    return [_linear(red), _linear(green), _linear(blue), 1.0]


def _mesh(record: dict, material: dict, model_id: str) -> trimesh.Trimesh:
    """Build one real triangle mesh with its material values."""
    try:
        geometry = part_geometry(model_id, record["id"])
    except ModelNotFound as error:
        raise ExportError(f"Part {record['id']} is gone.") from error

    vertices = np.asarray(geometry["vertices"], dtype=np.float64).reshape(-1, 3)
    faces = np.asarray(geometry["indices"], dtype=np.int64).reshape(-1, 3)
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(
        material=trimesh.visual.material.PBRMaterial(
            name=record["id"],
            baseColorFactor=_linear_rgba(material["colour"]),
            metallicFactor=material["metalness"],
            roughnessFactor=material["roughness"],
        )
    )
    return mesh


def _object_name(record: dict) -> str:
    """A safe OBJ object name: letters, digits, underscore and hyphen."""
    raw = f"{record.get('name') or 'part'}_{record['id']}"
    return OBJECT_NAME_RE.sub("_", raw).strip("_") or record["id"]


def _obj_text(
    meshes: list[trimesh.Trimesh], materials: list[dict], records: list[dict]
) -> tuple[str, str]:
    """Write one OBJ file and its MTL colour file."""
    obj = ["# Image3D Studio export", "mtllib model.mtl", ""]
    mtl = ["# Image3D Studio materials", ""]
    offset = 1

    for mesh, material, record in zip(meshes, materials, records):
        obj.append(f"o {_object_name(record)}")
        obj.append(f"usemtl {record['id']}")
        for vertex in np.asarray(mesh.vertices, dtype=float):
            obj.append(f"v {vertex[0]:.6f} {vertex[1]:.6f} {vertex[2]:.6f}")
        for face in np.asarray(mesh.faces, dtype=int):
            obj.append(
                f"f {face[0] + offset} {face[1] + offset} {face[2] + offset}"
            )
        obj.append("")
        offset += len(mesh.vertices)

        red, green, blue, _ = _rgba(material["colour"])
        shininess = max(1, int((1.0 - material["roughness"]) ** 2 * 1000))
        mtl.extend(
            [
                f"newmtl {record['id']}",
                "Ka 1.000000 1.000000 1.000000",
                f"Kd {red / 255:.6f} {green / 255:.6f} {blue / 255:.6f}",
                "Ks 0.050000 0.050000 0.050000",
                f"Ns {shininess}",
                "d 1.000000",
                "illum 2",
                f"Pr {material['roughness']:.3f}",
                f"Pm {material['metalness']:.3f}",
                "",
            ]
        )

    return "\n".join(obj) + "\n", "\n".join(mtl) + "\n"


def export_model(
    upload_id: str,
    model_id: str,
    *,
    materials: dict | None = None,
) -> dict:
    """Write one model to GLB, GLTF, OBJ and STL files in the storage folder."""
    try:
        model = load_model(model_id)
    except ModelNotFound as error:
        raise ExportError("The model is gone. Build the model again.") from error
    if model.get("upload_id") != upload_id:
        raise ExportError("The model does not belong to this image.")

    records = model.get("parts", [])
    if not records:
        raise ExportError("The model has no parts to export.")

    values = materials or {}
    scene = trimesh.Scene()
    meshes: list[trimesh.Trimesh] = []
    chosen: list[dict] = []
    for record in records:
        material = _material(record, values.get(record["id"]))
        mesh = _mesh(record, material, model_id)
        scene.add_geometry(
            mesh,
            node_name=record["id"],
            geom_name=_object_name(record),
        )
        meshes.append(mesh)
        chosen.append(material)
    materials_out = {record["id"]: material for record, material in zip(records, chosen)}

    export_id = unique_name()
    folder = storage_dir("exports") / export_id
    folder.mkdir(parents=True, exist_ok=False)

    written: list[str] = []
    try:
        # GLB: one binary file with the geometry and the materials.
        (folder / "model.glb").write_bytes(scene.export(file_type="glb"))
        written.append("model.glb")

        # GLTF: the buffer sits inside the JSON, so the file stands alone.
        gltf = trimesh.exchange.gltf.export_gltf(scene, embed_buffers=True)
        if "model.gltf" not in gltf:
            raise ExportError("The GLTF file could not be written.")
        (folder / "model.gltf").write_bytes(gltf["model.gltf"])
        written.append("model.gltf")

        # OBJ: the colours go to the model.mtl sidecar file.
        obj_text, mtl_text = _obj_text(meshes, chosen, records)
        (folder / "model.obj").write_text(obj_text, encoding="utf-8")
        (folder / "model.mtl").write_text(mtl_text, encoding="utf-8")
        written.extend(["model.obj", "model.mtl"])

        # STL has no parts and no colours, so join the parts into one shell.
        joined = trimesh.util.concatenate(meshes) if len(meshes) > 1 else meshes[0]
        (folder / "model.stl").write_bytes(joined.export(file_type="stl"))
        written.append("model.stl")
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    files = []
    for name in written:
        path = folder / name
        files.append(
            {
                "name": name,
                "format": path.suffix.lstrip(".").lower(),
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "download_url": f"/api/exports/{export_id}/files/{name}",
            }
        )

    metadata = {
        "id": export_id,
        "upload_id": upload_id,
        "model_id": model_id,
        "created_at": _now(),
        "formats": [item["format"] for item in files],
        "files": files,
        "parts": len(records),
        "triangles": model.get("statistics", {}).get("triangles", 0),
        "materials": materials_out,
        "note": "STL keeps the shape only, because the STL format has no colours.",
    }
    temporary = folder / f"{EXPORT_NAME}.tmp"
    temporary.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    temporary.replace(folder / EXPORT_NAME)

    logger.info(
        "Exported model %s to %s (%d files, %d triangles)",
        model_id,
        export_id,
        len(files),
        metadata["triangles"],
    )
    return metadata


def load_export(export_id: str) -> dict:
    """Return the saved facts of one export."""
    path = _folder(export_id) / EXPORT_NAME
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ExportNotFound(export_id) from error


def export_file(export_id: str, file_name: str) -> tuple[Path, str]:
    """Return one saved export file and its MIME type."""
    folder = _folder(export_id)
    match = FILE_NAME_RE.match(file_name or "")
    if not match:
        raise ExportNotFound(file_name)
    path = folder / file_name
    if not path.is_file():
        raise ExportNotFound(file_name)
    return path, MEDIA_TYPES[match.group(1)]


def list_exports(limit: int = 50) -> list[dict]:
    """Return the newest exports first, without the material details."""
    items: list[dict] = []
    for folder in storage_dir("exports").iterdir():
        if not folder.is_dir() or not EXPORT_ID_RE.match(folder.name):
            continue
        try:
            data = load_export(folder.name)
        except ExportNotFound:
            continue
        data.pop("materials", None)
        items.append(data)
    items.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return items[:limit]


__all__ = [
    "ExportError",
    "ExportNotFound",
    "MEDIA_TYPES",
    "export_file",
    "export_model",
    "list_exports",
    "load_export",
]
