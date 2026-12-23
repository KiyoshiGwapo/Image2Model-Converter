/**
 * Scene setup: lighting, ground, grid and axes.
 * Generated model meshes are added by the viewport.
 */

import * as THREE from 'three';

export const GRID_SIZE = 20;

export function buildScene() {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x11151c);
  scene.fog = new THREE.Fog(0x11151c, 24, 58);

  const hemisphere = new THREE.HemisphereLight(0xdfe9ff, 0x2b3038, 1.6);
  hemisphere.name = 'HemisphereLight';
  scene.add(hemisphere);

  const keyLight = new THREE.DirectionalLight(0xffffff, 3.2);
  keyLight.name = 'KeyLight';
  keyLight.position.set(6, 9, 9);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.camera.near = 1;
  keyLight.shadow.camera.far = 30;
  keyLight.shadow.camera.left = -10;
  keyLight.shadow.camera.right = 10;
  keyLight.shadow.camera.top = 10;
  keyLight.shadow.camera.bottom = -10;
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight(0x9fbcff, 1.2);
  fillLight.name = 'FillLight';
  fillLight.position.set(-6, 4, -5);
  scene.add(fillLight);

  // A soft light that follows the camera, so every side stays readable.
  const headLight = new THREE.DirectionalLight(0xffffff, 1.2);
  headLight.name = 'HeadLight';
  headLight.position.set(0, 2, 12);
  scene.add(headLight);

  const grid = new THREE.GridHelper(GRID_SIZE, GRID_SIZE, 0x3b485c, 0x232b36);
  grid.name = 'Grid';
  grid.position.y = 0.001;
  scene.add(grid);

  // Shadow catcher: invisible plane that only shows the shadows.
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(GRID_SIZE * 2, GRID_SIZE * 2),
    new THREE.ShadowMaterial({ opacity: 0.35 })
  );
  ground.name = 'GroundPlane';
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  const axes = new THREE.AxesHelper(2.5);
  axes.name = 'AxesHelper';
  scene.add(axes);

  return scene;
}
