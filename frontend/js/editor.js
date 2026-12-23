/**
 * Component selection, material editing and undo / redo.
 *
 * A part can be selected in the viewport or in the Components list. Material
 * edits change the Three.js material at once. Each finished edit goes into
 * one history stack, so Undo and Redo work for every part.
 *
 * Material values live in the 3D scene only. Saving them into a project file
 * arrives in Phase 6.
 */

const DEFAULT_ROUGHNESS = 0.45;
const DEFAULT_METALNESS = 0.05;

const el = {
  empty: document.getElementById('properties-empty'),
  form: document.getElementById('part-properties'),
  name: document.getElementById('property-name'),
  meta: document.getElementById('property-meta'),
  colour: document.getElementById('material-colour'),
  colourValue: document.getElementById('material-colour-value'),
  roughness: document.getElementById('material-roughness'),
  roughnessValue: document.getElementById('material-roughness-value'),
  metalness: document.getElementById('material-metalness'),
  metalnessValue: document.getElementById('material-metalness-value'),
  reset: document.getElementById('material-reset'),
  list: document.getElementById('component-list'),
  undo: document.getElementById('undo-button'),
  redo: document.getElementById('redo-button'),
};

let viewport = null;
let metadata = null;
let selectedPart = null;
let pending = null;
/** Object mode owns the Undo and Redo buttons and the viewport parts. */
let active = true;
/** Material values kept while another mode has the viewport. */
let parked = {};
const history = [];
let historyIndex = -1;
let onStatus = null;

function partById(partId) {
  return metadata?.parts.find((part) => part.id === partId) || null;
}

function partByComponent(componentId) {
  return metadata?.parts.find((part) => part.component_id === componentId) || null;
}

function percent(value) {
  return `${Math.round(Number(value) * 100)}%`;
}

function sameMaterial(a, b) {
  if (!a || !b) return true;
  return (
    a.colour === b.colour &&
    Math.abs(a.roughness - b.roughness) < 0.001 &&
    Math.abs(a.metalness - b.metalness) < 0.001
  );
}

function updateHistoryButtons() {
  if (!active) return;
  if (el.undo) el.undo.disabled = historyIndex < 0;
  if (el.redo) el.redo.disabled = historyIndex >= history.length - 1;
}

function renderMaterialValues(values) {
  if (!values) return;
  if (el.colour) el.colour.value = values.colour;
  if (el.colourValue) el.colourValue.textContent = values.colour;
  if (el.roughness) el.roughness.value = String(values.roughness);
  if (el.roughnessValue) el.roughnessValue.textContent = percent(values.roughness);
  if (el.metalness) el.metalness.value = String(values.metalness);
  if (el.metalnessValue) el.metalnessValue.textContent = percent(values.metalness);
}

function renderProperties() {
  const part = partById(selectedPart);
  if (!part) {
    if (el.form) el.form.hidden = true;
    if (el.empty) el.empty.hidden = false;
    return;
  }

  if (el.empty) el.empty.hidden = true;
  if (el.form) el.form.hidden = false;
  if (el.name) el.name.textContent = part.name;

  const size = part.bounds?.size || [0, 0, 0];
  const rows = [
    ['Part', part.id],
    ['Triangles', part.triangles.toLocaleString()],
    ['Size', `${size[0].toFixed(2)} × ${size[1].toFixed(2)} × ${size[2].toFixed(2)}`],
    ['Closed', part.watertight ? 'Yes' : 'No'],
  ];
  if (el.meta) {
    el.meta.replaceChildren(
      ...rows.flatMap(([label, value]) => {
        const dt = document.createElement('dt');
        dt.textContent = label;
        const dd = document.createElement('dd');
        dd.textContent = value;
        return [dt, dd];
      }),
    );
  }

  const material = viewport?.getMaterial(part.id);
  renderMaterialValues(
    material || {
      colour: part.colour,
      roughness: DEFAULT_ROUGHNESS,
      metalness: DEFAULT_METALNESS,
    },
  );
}

function renderListSelection() {
  if (!el.list) return;
  const componentId = partById(selectedPart)?.component_id || null;
  el.list.querySelectorAll('[data-component]').forEach((button) => {
    button.setAttribute(
      'aria-pressed',
      String(button.dataset.component === componentId),
    );
  });
}

function selectPart(partId, { silent = false } = {}) {
  const part = partById(partId);
  selectedPart = part ? part.id : null;
  pending = null;
  viewport?.setSelection(selectedPart);
  renderProperties();
  renderListSelection();
  if (!silent) {
    onStatus?.(part ? `Selected ${part.name}` : 'No component selected');
  }
}

function applyMaterial(partial) {
  if (!selectedPart) return;
  const current = viewport?.getMaterial(selectedPart);
  if (!current) return;
  const values = { ...current, ...partial };
  viewport.setMaterial(selectedPart, values);
  renderMaterialValues(values);
}

function beginEdit() {
  if (!selectedPart || pending) return;
  pending = viewport?.getMaterial(selectedPart) || null;
}

function commitEdit(label) {
  if (!selectedPart || !pending) return;
  const after = viewport?.getMaterial(selectedPart);
  if (!after || sameMaterial(pending, after)) {
    pending = null;
    return;
  }
  history.splice(historyIndex + 1);
  history.push({ label, partId: selectedPart, before: pending, after });
  historyIndex = history.length - 1;
  pending = null;
  updateHistoryButtons();
  onStatus?.(`${label} · ${partById(selectedPart)?.name || 'Part'}`);
}

function undo() {
  if (!active || historyIndex < 0) return;
  const entry = history[historyIndex];
  historyIndex -= 1;
  viewport?.setMaterial(entry.partId, entry.before);
  if (selectedPart !== entry.partId) {
    selectPart(entry.partId, { silent: true });
  } else {
    renderProperties();
  }
  updateHistoryButtons();
  onStatus?.(`Undo: ${entry.label}`);
}

function redo() {
  if (!active || historyIndex >= history.length - 1) return;
  historyIndex += 1;
  const entry = history[historyIndex];
  viewport?.setMaterial(entry.partId, entry.after);
  if (selectedPart !== entry.partId) {
    selectPart(entry.partId, { silent: true });
  } else {
    renderProperties();
  }
  updateHistoryButtons();
  onStatus?.(`Redo: ${entry.label}`);
}

function resetMaterial() {
  const part = partById(selectedPart);
  if (!part) return;
  beginEdit();
  applyMaterial({
    colour: part.colour,
    roughness: DEFAULT_ROUGHNESS,
    metalness: DEFAULT_METALNESS,
  });
  commitEdit('Material reset');
}

function setModel(next) {
  metadata = next;
  selectedPart = null;
  pending = null;
  parked = {};
  history.length = 0;
  historyIndex = -1;
  updateHistoryButtons();
  viewport?.setSelection(null);
  renderProperties();
  renderListSelection();
}

/** Collect the material edits and the history, for a project save. */
function getState() {
  const materials = {};
  for (const part of metadata?.parts || []) {
    const values = viewport?.getMaterial(part.id);
    if (values) materials[part.id] = values;
  }
  return {
    materials,
    selectedPart,
    history: history.slice(0, historyIndex + 1),
    historyIndex,
  };
}

/** Put saved material edits, the selection and the history back. */
function loadState(state = {}) {
  history.length = 0;
  historyIndex = -1;
  pending = null;

  if (!active) parked = { ...state.materials };

  for (const [partId, values] of Object.entries(state.materials || {})) {
    if (!partById(partId) || !values) continue;
    viewport?.setMaterial(partId, values);
  }

  const entries = Array.isArray(state.history)
    ? state.history.filter(
        (entry) =>
          entry &&
          partById(entry.partId) &&
          (entry.before || entry.after),
      )
    : [];
  history.push(...entries);
  const index = Number.isInteger(state.historyIndex) ? state.historyIndex : entries.length - 1;
  historyIndex = Math.min(Math.max(index, -1), entries.length - 1);
  updateHistoryButtons();

  selectPart(state.selectedPart ?? null, { silent: true });
}

/**
 * Turn Object mode on or off. Turn it off while the model is still in the
 * viewport, and on again after the model is back in it.
 */
function setActive(value) {
  if (Boolean(value) === active) return;
  if (!value) {
    pending = null;
    parked = getState().materials;
    active = false;
    return;
  }
  active = true;
  for (const [partId, values] of Object.entries(parked)) viewport?.setMaterial(partId, values);
  parked = {};
  viewport?.setSelection(selectedPart);
  renderProperties();
  renderListSelection();
  updateHistoryButtons();
}

export function setupEditor({ viewport: target, onStatus: status } = {}) {
  viewport = target || null;
  onStatus = status;

  if (viewport) {
    viewport.onSelect = (partId) => selectPart(partId);
  }

  el.list?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-component]');
    if (!button || !metadata) return;
    const part = partByComponent(button.dataset.component);
    if (part) selectPart(part.id);
  });

  el.colour?.addEventListener('input', () => {
    beginEdit();
    applyMaterial({ colour: el.colour.value });
  });
  el.colour?.addEventListener('change', () => commitEdit('Colour change'));

  el.roughness?.addEventListener('input', () => {
    beginEdit();
    applyMaterial({ roughness: Number(el.roughness.value) });
  });
  el.roughness?.addEventListener('change', () => commitEdit('Roughness change'));

  el.metalness?.addEventListener('input', () => {
    beginEdit();
    applyMaterial({ metalness: Number(el.metalness.value) });
  });
  el.metalness?.addEventListener('change', () => commitEdit('Metalness change'));

  el.reset?.addEventListener('click', resetMaterial);
  el.undo?.addEventListener('click', undo);
  el.redo?.addEventListener('click', redo);

  updateHistoryButtons();
  renderProperties();

  return { setModel, getState, loadState, setActive };
}
