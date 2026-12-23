/**
 * Frontend entry point: starts the 3D viewport, talks to the backend, and
 * wires the camera toolbar, the upload, the project actions and the two modes:
 * Material (a textured surface) and Object (analysis, model and editor). The
 * viewport shows the result of the chosen mode only.
 */

import { Viewport } from './viewport.js';
import { setupAnalysis } from './analysis.js';
import { setupEditor } from './editor.js';
import { setupExport } from './export.js';
import { setupMaterial } from './material.js';
import { setupModel } from './model.js';
import { setupProjects } from './project.js';
import { setupRender } from './render.js';
import { setMaxUploadMb, setupUploader } from './upload.js';

const viewportCanvas = document.getElementById('viewport-canvas');
const messageEl = document.getElementById('viewport-message');
const backendChip = document.getElementById('backend-status');
const backendText = document.getElementById('backend-status-text');
const statusEl = document.getElementById('status-message');
const modelInfoEl = document.getElementById('model-info');
const systemInfoEl = document.getElementById('system-info');
const projectionButton = document.getElementById('projection-toggle');

const modeButtons = {
  material: document.getElementById('mode-material'),
  object: document.getElementById('mode-object'),
};

let uploadName = null;
let mode = 'material';
/** The upload record of the image on screen. */
let source = null;
/** The last object model with its part data, so a mode change can show it again. */
let objectResult = null;
/** Upload id of the object build or load that still runs. */
let objectPending = null;
let materialTriangles = 0;

function setStatus(text) {
  statusEl.textContent = text;
}

function showViewportError(text) {
  messageEl.textContent = text;
  messageEl.hidden = false;
}

function startViewport() {
  let viewport;
  try {
    viewport = new Viewport(viewportCanvas);
  } catch (error) {
    showViewportError(`3D viewport failed to start: ${error.message}. Check that WebGL is enabled.`);
    setStatus('Viewport error');
    return null;
  }

  viewport.start();

  document.querySelectorAll('[data-view]').forEach((button) => {
    button.addEventListener('click', () => {
      viewport.setView(button.dataset.view);
      setStatus(`Camera: ${button.dataset.view} view`);
    });
  });

  document.getElementById('reset-camera').addEventListener('click', () => {
    viewport.setView('default');
    setStatus('Camera reset');
  });

  projectionButton.addEventListener('click', () => {
    const next = viewport.projection === 'perspective' ? 'orthographic' : 'perspective';
    viewport.setProjection(next);
    projectionButton.textContent = next === 'perspective' ? 'Perspective' : 'Orthographic';
    setStatus(`Camera: ${next} projection`);
  });

  return viewport;
}

async function checkBackend() {
  try {
    const response = await fetch('/api/health', { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    backendChip.classList.remove('offline');
    backendChip.classList.add('online');
    backendText.textContent = `Backend ${data.version}`;
    const system = data.system || {};
    if (data.limits?.max_upload_mb) setMaxUploadMb(data.limits.max_upload_mb);
    systemInfoEl.textContent = [
      system.platform,
      system.cpu_count ? `${system.cpu_count} CPU cores` : null,
      system.ram_gb ? `${system.ram_gb} GB RAM` : null,
      system.torch_installed ? 'PyTorch found' : 'PyTorch not installed',
    ]
      .filter(Boolean)
      .join(' · ');
    setStatus('Ready');
  } catch (error) {
    backendChip.classList.remove('online');
    backendChip.classList.add('offline');
    backendText.textContent = 'Backend offline';
    setStatus(`Cannot reach the backend (${error.message}). Start it with: python run.py`);
  }
}

const viewport = startViewport();

const analysis = setupAnalysis({ onStatus: setStatus });
const editor = setupEditor({ viewport, onStatus: setStatus });
const material = setupMaterial({
  viewport,
  onStatus: setStatus,
  onReady: (ready, triangles) => {
    materialTriangles = triangles;
    syncActions();
  },
});
const renders = setupRender({
  onStatus: setStatus,
  getRequest: () => workRequest('render'),
});
const exports = setupExport({
  onStatus: setStatus,
  getRequest: () => workRequest('export'),
});
const model = setupModel({
  onStatus: setStatus,
  onModel: ({ model: metadata, parts }) => {
    objectResult = { model: metadata, parts };
    if (mode === 'object') viewport?.setModel(metadata, parts);
    editor.setModel(metadata);
    syncActions();
  },
});

/** URL and body of a render or export of what the current mode shows. */
function workRequest(action) {
  if (mode === 'material') {
    const settings = material.getSettings();
    if (!settings) return null;
    return { url: `/api/uploads/${material.getUploadId()}/surface/${action}`, body: settings };
  }
  if (!objectResult) return null;
  const metadata = objectResult.model;
  return {
    url: `/api/uploads/${metadata.upload_id}/${action}`,
    body: { model_id: metadata.id, materials: editor.getState().materials },
  };
}

/** Render, Export and the triangle count follow the current mode. */
function syncActions() {
  const triangles =
    mode === 'material' ? materialTriangles : (objectResult?.model.statistics.triangles ?? 0);
  const ready = mode === 'material' ? triangles > 0 : Boolean(objectResult);
  renders.setReady(ready);
  exports.setReady(ready);
  modelInfoEl.textContent = `${triangles.toLocaleString()} triangles`;
}

async function buildObject(record) {
  objectPending = record.id;
  await analysis.analyze(record);
  if (source?.id !== record.id) return;
  await model.build(record);
  if (objectPending === record.id) objectPending = null;
}

function clearObject() {
  objectResult = null;
  objectPending = null;
  editor.setModel(null);
  analysis.reset();
  model.reset();
}

function showModePanels() {
  document.body.dataset.appMode = mode;
  for (const [name, button] of Object.entries(modeButtons)) {
    button.setAttribute('aria-pressed', String(name === mode));
  }
  document.querySelectorAll('[data-mode]').forEach((panel) => {
    panel.hidden = panel.dataset.mode !== mode;
  });
}

function setMode(next) {
  if (next === mode) return;
  if (mode === 'object') editor.setActive(false);
  else material.setActive(false);
  viewport?.clearModel();
  mode = next;
  showModePanels();
  setStatus(mode === 'object' ? 'Object mode' : 'Material mode');

  if (mode === 'material') {
    material.setActive(true);
    if (source) material.load(source);
  } else {
    // A model of an earlier image is not the result for this one.
    if (objectResult && objectResult.model.upload_id !== source?.id) {
      objectResult = null;
      editor.setModel(null);
    }
    if (objectResult) viewport?.setModel(objectResult.model, objectResult.parts);
    editor.setActive(true);
    if (!objectResult && source && objectPending !== source.id) buildObject(source);
  }
  syncActions();
}

const uploader = setupUploader({
  onStatus: setStatus,
  onUploaded: (record) => {
    // A new photo is a new project, so Save cannot overwrite the last one.
    projects.detach();
    uploadName = record.original_filename || null;
    source = record;
    material.reset();
    if (mode === 'material') {
      viewport?.clearModel();
      clearObject();
      renders.reset();
      exports.reset();
      material.load(record);
    } else {
      model.cancel();
      buildObject(record);
    }
  },
});

function resetWorkspace() {
  material.reset();
  viewport?.clearModel();
  viewport?.setSelection(null);
  clearObject();
  renders.reset();
  exports.reset();
  uploader.reset();
  uploadName = null;
  source = null;
  syncActions();
}

async function applyProject(data, isLatest) {
  resetWorkspace();
  const kind = data.kind === 'material' ? 'material' : 'object';
  setMode(kind);
  uploader.show(data.upload);
  uploadName = data.upload?.original_filename || null;
  source = data.upload;
  if (kind === 'material') return material.show(data.material, data.settings);

  objectPending = data.upload.id;
  analysis.show(data.analysis);
  const loaded = await model.loadExisting(data.model);
  if (objectPending === data.upload.id) objectPending = null;
  if (!isLatest()) return false;
  const state = data.state || {};
  editor.loadState({
    materials: state.materials || {},
    selectedPart: state.selected_part || null,
    history: state.history || [],
    historyIndex: state.history_index ?? -1,
  });
  return Boolean(loaded);
}

function projectSnapshot() {
  if (mode === 'material') {
    const settings = material.getSettings();
    if (!settings) return null;
    return { kind: 'material', uploadId: material.getUploadId(), settings };
  }
  const metadata = objectResult?.model;
  if (!metadata?.upload_id || !metadata?.id) return null;
  return {
    kind: 'object',
    uploadId: metadata.upload_id,
    modelId: metadata.id,
    ...editor.getState(),
  };
}

function defaultProjectName() {
  const base = (uploadName || '').replace(/\.[^.]+$/, '').trim();
  // The server accepts names of at most 80 characters.
  return base ? `${base.slice(0, 72).trim()} project` : 'My Project';
}

const projects = setupProjects({
  onStatus: setStatus,
  getSnapshot: projectSnapshot,
  applyProject,
  resetWorkspace,
  defaultName: defaultProjectName,
});

for (const [name, button] of Object.entries(modeButtons)) {
  button.addEventListener('click', () => {
    if (name === mode) return;
    projects.supersede();
    setMode(name);
  });
}
editor.setActive(false);
material.setActive(true);
showModePanels();

// Small hook for development and debugging in the browser console.
window.image3d = { viewport, projects, editor, model, renders, exports, material };

if (viewport) setStatus('Viewport ready');
checkBackend();
