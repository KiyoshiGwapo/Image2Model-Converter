/**
 * Material surface: the textured slab, ball or cube made from a photo.
 *
 * The backend sends the geometry and four PNG maps. This file turns them into
 * a mesh and keeps its material in step with the settings.
 */

import * as THREE from 'three';

// The scene lights are strong, because Object mode needs them. These values bring
// a rough surface back to the colours of the photo.
const MATTE = { shade: 0.52, environment: 0.3, specular: 0.3 };
// A smooth surface shows the studio, so that the roughness slider is easy to see.
const GLOSSY = { shade: 0.38, environment: 1.3, specular: 1 };
// From this roughness on, a surface is fully matte.
const MATTE_ROUGHNESS = 0.7;
// Metal has no colour of its own, only reflections, so it is not darkened.
const METAL = { shade: 1, environment: 1 };
// Studio walls, from the floor over the horizon to the ceiling (linear light).
const STUDIO_FLOOR = 0.25;
const STUDIO_HORIZON = 0.6;
const STUDIO_CEILING = 1.2;

/** Load the base colour, normal and roughness maps. Rejects when one fails. */
export async function loadSurfaceMaps(urls, anisotropy = 1) {
  const loader = new THREE.TextureLoader();
  const names = ['basecolor', 'normal', 'roughness'];
  const results = await Promise.allSettled(names.map((name) => loader.loadAsync(urls[name])));

  const failed = results.findIndex((result) => result.status === 'rejected');
  if (failed !== -1) {
    for (const result of results) result.value?.dispose();
    throw new Error(`The ${names[failed]} map could not be loaded.`);
  }

  const maps = {};
  names.forEach((name, index) => {
    const texture = results[index].value;
    // Only the base colour holds colour; the other maps hold plain numbers.
    texture.colorSpace = name === 'basecolor' ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    texture.anisotropy = anisotropy;
    maps[name] = texture;
  });
  return maps;
}

export function disposeSurfaceMaps(maps) {
  for (const texture of Object.values(maps || {})) texture?.dispose();
}

/** A soft studio made of light panels, so that rough and shiny look different. */
export function createStudioEnvironment(renderer) {
  const studio = new THREE.Scene();
  const disposables = [];
  const addMesh = (geometry, colour, strength, side) => {
    const material = new THREE.MeshBasicMaterial({ color: colour, side });
    material.color.multiplyScalar(strength);
    const mesh = new THREE.Mesh(geometry, material);
    studio.add(mesh);
    disposables.push(geometry, material);
    return mesh;
  };
  const addPanel = (width, height, colour, strength, position) => {
    const panel = addMesh(new THREE.PlaneGeometry(width, height), colour, strength, THREE.DoubleSide);
    panel.position.set(...position);
    panel.lookAt(0, 0, 0);
  };

  // Grey walls that fade from floor to ceiling give metal something to reflect
  // on every side.
  const walls = new THREE.SphereGeometry(10, 32, 16);
  const heights = walls.getAttribute('position');
  const shades = [];
  for (let index = 0; index < heights.count; index += 1) {
    const up = heights.getY(index) / 10;
    const end = up > 0 ? STUDIO_CEILING : STUDIO_FLOOR;
    const shade = THREE.MathUtils.lerp(STUDIO_HORIZON, end, Math.abs(up));
    shades.push(shade, shade, shade);
  }
  walls.setAttribute('color', new THREE.Float32BufferAttribute(shades, 3));
  addMesh(walls, 0xffffff, 1, THREE.BackSide).material.vertexColors = true;
  addPanel(8, 8, 0xffffff, 4, [0, 9, 0]);
  addPanel(4, 9, 0xfff2e0, 3, [8, 3, 5]);
  addPanel(3, 9, 0xdbe7ff, 2, [-9, 2, -2]);
  addPanel(10, 2, 0xffffff, 1.5, [0, 3, -9]);

  const generator = new THREE.PMREMGenerator(renderer);
  const target = generator.fromScene(studio, 0.03);
  generator.dispose();
  for (const item of disposables) item.dispose();
  return target.texture;
}

/** Build the mesh. It stands on the grid, with its lowest point at y = 0. */
export function createSurface(data, maps, settings, envMap) {
  if (!data?.vertices?.length || !data?.indices?.length) {
    throw new Error('The surface has no geometry.');
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(data.vertices, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(data.uvs, 2));
  geometry.setIndex(new THREE.Uint32BufferAttribute(data.indices, 1));
  if (data.normals?.length === data.vertices.length) {
    geometry.setAttribute('normal', new THREE.Float32BufferAttribute(data.normals, 3));
  } else {
    geometry.computeVertexNormals();
  }
  geometry.computeBoundingBox();

  // The physical material is the standard one plus control of the reflection.
  const material = new THREE.MeshPhysicalMaterial({
    map: maps.basecolor,
    normalMap: maps.normal,
    roughnessMap: maps.roughness,
    envMap,
  });

  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = 'Surface';
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  mesh.position.y = -geometry.boundingBox.min.y;

  const box = geometry.boundingBox.clone().translate(mesh.position);

  const surface = { mesh, box, settings: {} };
  applySurfaceSettings(surface, settings);
  return surface;
}

/** Apply roughness, metalness, bump and invert without new geometry. */
export function applySurfaceSettings(surface, settings = {}) {
  Object.assign(surface.settings, settings);
  const { roughness, metalness, bump, invert } = surface.settings;
  const material = surface.mesh.material;
  if (Number.isFinite(roughness)) material.roughness = roughness;
  if (Number.isFinite(metalness)) material.metalness = metalness;
  const { lerp } = THREE.MathUtils;
  const matte = Math.min(material.roughness / MATTE_ROUGHNESS, 1);
  const shade = lerp(GLOSSY.shade, MATTE.shade, matte);
  const environment = lerp(GLOSSY.environment, MATTE.environment, matte);
  material.color.setScalar(lerp(shade, METAL.shade, material.metalness));
  material.envMapIntensity = lerp(environment, METAL.environment, material.metalness);
  material.specularIntensity = lerp(GLOSSY.specular, MATTE.specular, matte);
  if (Number.isFinite(bump)) material.normalScale.setScalar(invert ? -bump : bump);
}

export function disposeSurface(surface) {
  surface.mesh.geometry.dispose();
  surface.mesh.material.dispose();
}
