/**
 * Viewport: binds renderer, scene, cameras and controls into one object and
 * drives the render loop.
 */

import * as THREE from 'three';
import { buildScene } from './three/scene.js';
import { CameraRig } from './three/camera.js';
import { createModelGroup } from './three/model.js';
import { createRenderer } from './three/renderer.js';
import { createControls } from './three/controls.js';
import {
  applySurfaceSettings,
  createStudioEnvironment,
  createSurface,
  disposeSurface,
  disposeSurfaceMaps,
  loadSurfaceMaps,
} from './three/surface.js';

export class Viewport {
  constructor(canvas) {
    this.canvas = canvas;
    this.onFrame = null;
    this.renderer = createRenderer(canvas);
    this.scene = buildScene();
    this.cameraRig = new CameraRig(this._aspect());
    this.controls = createControls(this.cameraRig.activeCamera, canvas);
    this.clock = new THREE.Clock();
    this.modelGroup = null;
    this.modelDisposables = null;
    this.surface = null;
    this.environment = null;
    this.headLight = this.scene.getObjectByName('HeadLight') || null;
    this.partMeshes = new Map();
    this.onSelect = null;
    this.outlineMaterial = new THREE.MeshBasicMaterial({
      color: 0x9cc2ff,
      side: THREE.BackSide,
    });
    this.raycaster = new THREE.Raycaster();
    this.pointerStart = null;
    this._bindPointer();

    this._resizeObserver = new ResizeObserver(() => this.resize());
    this._resizeObserver.observe(canvas.parentElement || canvas);
    this.resize();
  }

  start() {
    this.renderer.setAnimationLoop(() => this._tick());
  }

  stop() {
    this.renderer.setAnimationLoop(null);
    this._resizeObserver.disconnect();
  }

  setView(name) {
    this.cameraRig.setView(name);
    this._syncControls();
  }

  setProjection(mode) {
    this.cameraRig.setProjection(mode);
    this._syncControls();
  }

  /** Replace the scene model with the parts from the API and frame them. */
  setModel(model, parts) {
    this.clearModel();
    const built = createModelGroup(model, parts);
    this.scene.add(built.group);
    this.modelGroup = built.group;
    this.modelDisposables = { geometries: built.geometries, materials: built.materials };
    this.partMeshes.clear();
    built.group.traverse((child) => {
      if (child.isMesh && child.userData.partId) {
        this.partMeshes.set(child.userData.partId, child);
      }
    });
    this.cameraRig.focus(built.box);
    this._syncControls();
    return {
      parts: built.group.children.length,
      triangles: model.statistics?.triangles ?? 0,
    };
  }

  /** Load the maps of a material. Rejects when a file fails. */
  async loadSurfaceMaps(urls) {
    return loadSurfaceMaps(urls, this.renderer.capabilities.getMaxAnisotropy());
  }

  /** Replace the model or surface with a textured surface. */
  setSurface(geometry, maps, settings, { keepCamera = false } = {}) {
    this.environment ||= createStudioEnvironment(this.renderer);
    // Build first: bad data then leaves the present view as it is.
    const surface = createSurface(geometry, maps, settings, this.environment);
    this.clearModel();
    this.scene.add(surface.mesh);
    this.surface = surface;
    if (!keepCamera) {
      this.cameraRig.focus(surface.box);
      this._syncControls();
    }
  }

  /** Change roughness, metalness, bump and invert of the surface. */
  updateSurface(settings) {
    if (this.surface) applySurfaceSettings(this.surface, settings);
  }

  /** Free the textures of a maps object. The caller owns them. */
  disposeSurfaceMaps(maps) {
    disposeSurfaceMaps(maps);
  }

  /** Select a part: draw an outline and a soft glow on it. */
  setSelection(partId) {
    for (const [id, mesh] of this.partMeshes) {
      const selected = id === partId;
      const outline = this._outlineFor(mesh);
      outline.visible = selected;
      if (mesh.material.emissive) {
        mesh.material.emissive.setHex(selected ? 0x1b3c73 : 0x000000);
      }
    }
  }

  /** Change the material of one part. */
  setMaterial(partId, values) {
    const mesh = this.partMeshes.get(partId);
    if (!mesh) return null;
    if (values.colour) mesh.material.color.set(values.colour);
    if (Number.isFinite(values.roughness)) mesh.material.roughness = values.roughness;
    if (Number.isFinite(values.metalness)) mesh.material.metalness = values.metalness;
    return this.getMaterial(partId);
  }

  /** Read the live material values of one part. */
  getMaterial(partId) {
    const mesh = this.partMeshes.get(partId);
    if (!mesh) return null;
    return {
      colour: `#${mesh.material.color.getHexString()}`,
      roughness: mesh.material.roughness,
      metalness: mesh.material.metalness,
    };
  }

  _outlineFor(mesh) {
    if (mesh.userData.outline) return mesh.userData.outline;
    const outline = new THREE.Mesh(mesh.geometry, this.outlineMaterial);
    outline.scale.setScalar(1.02);
    outline.visible = false;
    outline.raycast = () => {};
    outline.name = `${mesh.name} outline`;
    mesh.add(outline);
    mesh.userData.outline = outline;
    return outline;
  }

  _bindPointer() {
    this.canvas.addEventListener('pointerdown', (event) => {
      if (event.button !== 0) return;
      this.pointerStart = { x: event.clientX, y: event.clientY };
    });
    this.canvas.addEventListener('pointerup', (event) => {
      const start = this.pointerStart;
      this.pointerStart = null;
      if (!start || event.button !== 0) return;
      // A drag turns the camera; a short press picks a part.
      if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > 5) return;
      this._pick(event);
    });
  }

  _pick(event) {
    if (!this.modelGroup || !this.partMeshes.size) return;
    const rect = this.canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const pointer = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    this.raycaster.setFromCamera(pointer, this.cameraRig.activeCamera);
    const hits = this.raycaster.intersectObjects([...this.partMeshes.values()], false);
    this.onSelect?.(hits.length ? hits[0].object.userData.partId : null);
  }

  /** Remove the model or surface. Surface maps are not disposed. */
  clearModel() {
    if (this.surface) {
      this.scene.remove(this.surface.mesh);
      disposeSurface(this.surface);
      this.surface = null;
    }
    if (this.modelGroup) {
      this.scene.remove(this.modelGroup);
      for (const geometry of this.modelDisposables?.geometries || []) geometry.dispose();
      for (const material of this.modelDisposables?.materials || []) material.dispose();
      this.modelGroup = null;
      this.modelDisposables = null;
      this.partMeshes.clear();
    }
  }

  get projection() {
    return this.cameraRig.mode;
  }

  resize() {
    const parent = this.canvas.parentElement;
    if (!parent) return;
    const width = Math.max(parent.clientWidth, 1);
    const height = Math.max(parent.clientHeight, 1);
    this.renderer.setSize(width, height, false);
    this.cameraRig.setAspect(width / height);
    if (this.modelGroup || this.surface) {
      this.cameraRig.refit();
      this._syncControls();
    }
  }

  _tick() {
    this.controls.update(this.clock.getDelta());
    if (this.headLight) this.headLight.position.copy(this.cameraRig.activeCamera.position);
    this.renderer.render(this.scene, this.cameraRig.activeCamera);
    if (this.onFrame) this.onFrame(this.renderer.info);
  }

  _syncControls() {
    this.controls.object = this.cameraRig.activeCamera;
    this.controls.target.copy(this.cameraRig.focusCentre);
    this.controls.update();
  }

  _aspect() {
    const parent = this.canvas.parentElement;
    if (!parent) return 1;
    return Math.max(parent.clientWidth, 1) / Math.max(parent.clientHeight, 1);
  }
}
