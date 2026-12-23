/**
 * Camera rig with a perspective and an orthographic camera.
 * Both cameras look at the same target, so switching view mode keeps the
 * current angle. The rig can frame a model of any size.
 */

import * as THREE from 'three';

export const VIEW_TARGET = new THREE.Vector3(0, 1, 0);

const PERSPECTIVE_FOV = 45;
const DEFAULT_ORTHO_HEIGHT = 12;

export const VIEW_DIRECTIONS = {
  front: new THREE.Vector3(0, 0, 1),
  back: new THREE.Vector3(0, 0, -1),
  left: new THREE.Vector3(-1, 0, 0),
  right: new THREE.Vector3(1, 0, 0),
  top: new THREE.Vector3(0, 1, 0),
  bottom: new THREE.Vector3(0, -1, 0),
  default: new THREE.Vector3(0.75, 0.55, 0.95).normalize(),
};

export class CameraRig {
  constructor(aspect = 1) {
    this.mode = 'perspective';
    this.aspect = aspect;
    this.focusCentre = VIEW_TARGET.clone();
    this.focusRadius = 4;
    this.orthoHeight = DEFAULT_ORTHO_HEIGHT;

    this.perspectiveCamera = new THREE.PerspectiveCamera(PERSPECTIVE_FOV, aspect, 0.1, 500);
    this.orthographicCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, -200, 500);

    const start = this.focusCentre
      .clone()
      .add(VIEW_DIRECTIONS.default.clone().multiplyScalar(this._perspectiveDistance()));
    this.perspectiveCamera.position.copy(start);
    this.orthographicCamera.position.copy(start);
    this._aim(this.perspectiveCamera);
    this._aim(this.orthographicCamera);
    this.setAspect(aspect);
  }

  get activeCamera() {
    return this.mode === 'perspective' ? this.perspectiveCamera : this.orthographicCamera;
  }

  /** Frame a box: move the target to its centre and fit its size. */
  focus(box) {
    const centre = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    this.focusCentre.copy(centre);
    this.focusRadius = Math.max(size.length() / 2, 0.4);
    this.setAspect(this.aspect);
    this.setView('default');
  }

  /** Keep the current angle, but fit the model to the new viewport size. */
  refit() {
    const camera = this.activeCamera;
    const direction = camera.position.clone().sub(this.focusCentre);
    if (direction.lengthSq() < 0.0001) direction.copy(VIEW_DIRECTIONS.default);
    direction.normalize();
    const distance = this.mode === 'perspective' ? this._perspectiveDistance() : this.orthoHeight;
    camera.position.copy(this.focusCentre).add(direction.multiplyScalar(distance));
    this._aim(camera);
  }

  /** Point the camera along a named axis at the focus distance. */
  setView(name) {
    const direction = VIEW_DIRECTIONS[name] || VIEW_DIRECTIONS.default;
    const camera = this.activeCamera;
    const distance = this.mode === 'perspective' ? this._perspectiveDistance() : this.orthoHeight;
    camera.position.copy(this.focusCentre).add(direction.clone().multiplyScalar(distance));
    camera.up.set(0, 1, 0);
    if (name === 'top' || name === 'bottom') {
      camera.up.set(0, 0, name === 'top' ? -1 : 1);
    }
    this._aim(camera);
  }

  /** Switch between perspective and orthographic projection. */
  setProjection(mode) {
    if (mode !== 'perspective' && mode !== 'orthographic') return;
    if (mode === this.mode) return;
    const from = this.activeCamera;
    this.mode = mode;
    const to = this.activeCamera;
    to.position.copy(from.position);
    to.up.copy(from.up);
    to.quaternion.copy(from.quaternion);
    this._aim(to);
    this.setAspect(this.aspect);
  }

  setAspect(aspect) {
    this.aspect = Math.max(aspect, 0.1);
    this.perspectiveCamera.aspect = this.aspect;
    this.perspectiveCamera.updateProjectionMatrix();

    this.orthoHeight = this._orthoHeight();
    const halfHeight = this.orthoHeight / 2;
    const halfWidth = halfHeight * this.aspect;
    this.orthographicCamera.left = -halfWidth;
    this.orthographicCamera.right = halfWidth;
    this.orthographicCamera.top = halfHeight;
    this.orthographicCamera.bottom = -halfHeight;
    this.orthographicCamera.updateProjectionMatrix();
  }

  /** Distance at which a sphere of the focus radius fills the view.
   *  The narrower of the two field angles decides the distance, so a tall or
   *  a narrow viewport still shows the whole model.
   */
  _perspectiveDistance() {
    const vertical = THREE.MathUtils.degToRad(this.perspectiveCamera.fov) / 2;
    const horizontal = Math.atan(Math.tan(vertical) * this.aspect);
    return Math.max(2.0, (this.focusRadius / Math.sin(Math.min(vertical, horizontal))) * 1.1);
  }

  /** Orthographic height that keeps the whole model inside the view. */
  _orthoHeight() {
    const byHeight = this.focusRadius * 2.6;
    const byWidth = (this.focusRadius * 2.2) / this.aspect;
    return Math.max(2.5, byHeight, byWidth);
  }

  _aim(camera) {
    camera.lookAt(this.focusCentre);
    camera.updateMatrixWorld();
  }
}
