/**
 * Turn model part data from the API into Three.js meshes.
 *
 * The backend sends vertices, triangle indices and normals. Each part gets
 * its own mesh and its own material, so Phase 5 can edit a part on its own.
 */

import * as THREE from 'three';

export function createModelGroup(model, parts) {
  const group = new THREE.Group();
  group.name = 'Model';
  const geometries = [];
  const materials = [];

  for (const part of model.parts) {
    const data = parts[part.id];
    if (!data?.vertices?.length || !data?.indices?.length) continue;

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(data.vertices, 3));
    if (data.normals?.length === data.vertices.length) {
      geometry.setAttribute('normal', new THREE.Float32BufferAttribute(data.normals, 3));
    }
    geometry.setIndex(new THREE.Uint32BufferAttribute(data.indices, 1));
    if (!data.normals?.length) geometry.computeVertexNormals();

    const material = new THREE.MeshStandardMaterial({
      color: new THREE.Color(part.colour || '#c8d0dc'),
      roughness: 0.45,
      metalness: 0.05,
      side: THREE.DoubleSide,
    });

    const mesh = new THREE.Mesh(geometry, material);
    mesh.name = `${part.name} (${part.id})`;
    mesh.userData.partId = part.id;
    mesh.userData.componentId = part.component_id;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);

    geometries.push(geometry);
    materials.push(material);
  }

  // Stand the model on the grid, with its lowest point at y = 0.
  const lowest = Number(model.bounds?.min?.[1] ?? 0);
  group.position.y = -lowest;

  const box = new THREE.Box3(
    new THREE.Vector3(...(model.bounds?.min || [0, 0, 0])),
    new THREE.Vector3(...(model.bounds?.max || [0, 0, 0])),
  );
  box.min.y += group.position.y;
  box.max.y += group.position.y;

  return { group, geometries, materials, box };
}
