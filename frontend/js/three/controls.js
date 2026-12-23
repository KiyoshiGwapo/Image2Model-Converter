/** Orbit controls: rotate, zoom and pan around the view target. */

import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { VIEW_TARGET } from './camera.js';

export function createControls(camera, domElement) {
  const controls = new OrbitControls(camera, domElement);
  controls.target.copy(VIEW_TARGET);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.rotateSpeed = 0.8;
  controls.zoomSpeed = 0.9;
  controls.panSpeed = 0.8;
  controls.minDistance = 1.5;
  controls.maxDistance = 60;
  controls.maxPolarAngle = Math.PI * 0.98;
  controls.screenSpacePanning = true;
  controls.update();
  return controls;
}
