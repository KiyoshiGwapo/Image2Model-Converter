/**
 * Material mode: turns the uploaded photo into a textured surface.
 *
 * The server makes the colours, the texture maps and the geometry. This module
 * fills the Material panels, keeps the settings with their own undo history
 * and hands the surface to the viewport. Every request carries a number, so an
 * old answer never lands on top of a newer one.
 */

const el = {
  status: document.getElementById('colour-status'),
  swatches: document.getElementById('colour-list'),
  mapsEmpty: document.getElementById('map-empty'),
  maps: document.getElementById('map-list'),
  error: document.getElementById('material-error'),
  presets: document.querySelectorAll('[data-preset]'),
  shapes: document.querySelectorAll('[data-shape]'),
  roughness: document.getElementById('surface-roughness'),
  roughnessValue: document.getElementById('surface-roughness-value'),
  metalness: document.getElementById('surface-metalness'),
  metalnessValue: document.getElementById('surface-metalness-value'),
  bump: document.getElementById('surface-bump'),
  bumpValue: document.getElementById('surface-bump-value'),
  repeat: document.getElementById('surface-repeat'),
  repeatValue: document.getElementById('surface-repeat-value'),
  invert: document.getElementById('surface-invert'),
  reset: document.getElementById('surface-reset'),
  undo: document.getElementById('undo-button'),
  redo: document.getElementById('redo-button'),
};

const DEFAULTS = {
  preset: 'stone',
  shape: 'slab',
  roughness: 0.9,
  metalness: 0,
  bump: 0.5,
  repeat: 1,
  invert: false,
};

const SLIDERS = [
  ['roughness', 'Roughness'],
  ['metalness', 'Metalness'],
  ['bump', 'Bump'],
  ['repeat', 'Repeat'],
];

const MAP_LABELS = [
  ['basecolor', 'Base colour'],
  ['height', 'Height'],
  ['normal', 'Normal'],
  ['roughness', 'Roughness'],
];

let viewport = null;
let onStatus = null;
let onReady = null;
let active = false;

let uploadId = null;
let material = null;
let settings = null;
let maps = null;
let geometry = null;
/** Shape of the surface that is in the viewport now, or null. */
let shownShape = null;

let loadRequest = 0;
let geometryRequest = 0;
let loading = false;
let geometryPending = false;
let requestedKey = null;

const history = [];
let historyIndex = -1;

function percent(value) {
  return `${Math.round(Number(value) * 100)}%`;
}

function showError(text) {
  el.error.textContent = text;
  el.error.hidden = false;
}

function clearError() {
  el.error.hidden = true;
  el.error.textContent = '';
}

async function readJson(url, options, what) {
  const response = await fetch(url, { cache: 'no-store', ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : null;
    throw new Error(detail || `${what} failed (HTTP ${response.status}).`);
  }
  return data;
}

function notifyReady() {
  onReady?.(Boolean(geometry), geometry?.statistics?.triangles ?? 0);
}

function updateHistoryButtons() {
  if (!active) return;
  if (el.undo) el.undo.disabled = historyIndex <= 0;
  if (el.redo) el.redo.disabled = historyIndex >= history.length - 1;
}

function renderControls() {
  const values = settings || DEFAULTS;
  const off = !settings;

  el.presets.forEach((button) => {
    button.disabled = off;
    button.setAttribute('aria-pressed', String(!off && button.dataset.preset === values.preset));
  });
  el.shapes.forEach((button) => {
    button.disabled = off;
    button.setAttribute('aria-pressed', String(!off && button.dataset.shape === values.shape));
  });

  for (const [key] of SLIDERS) {
    el[key].disabled = off;
    el[key].value = String(values[key]);
    el[`${key}Value`].textContent = key === 'repeat' ? `${values[key]}×` : percent(values[key]);
  }
  el.invert.disabled = off;
  el.invert.checked = Boolean(values.invert);
  el.reset.disabled = off;
}

function renderRecord() {
  const colours = material?.colours || [];
  el.swatches.replaceChildren(
    ...colours.map(({ colour, share }) => {
      const item = document.createElement('li');
      item.className = 'colour-item';
      const swatch = document.createElement('span');
      swatch.className = 'colour-swatch';
      swatch.style.background = colour;
      swatch.setAttribute('aria-hidden', 'true');
      const name = document.createElement('span');
      name.textContent = colour;
      const part = document.createElement('span');
      part.className = 'colour-share';
      part.textContent = percent(share);
      item.append(swatch, name, part);
      return item;
    }),
  );
  el.swatches.hidden = colours.length === 0;

  const links = MAP_LABELS.filter(([key]) => material?.maps?.[key]).map(([key, label]) => {
    const link = document.createElement('a');
    link.className = 'map-item';
    link.href = material.maps[key];
    link.target = '_blank';
    link.rel = 'noopener';
    link.title = `Open the ${label.toLowerCase()} map in a new tab`;
    const image = document.createElement('img');
    image.src = material.maps[key];
    image.alt = '';
    const name = document.createElement('span');
    name.textContent = label;
    link.append(image, name);
    return link;
  });
  el.maps.replaceChildren(...links);
  el.maps.hidden = links.length === 0;
  el.mapsEmpty.hidden = links.length > 0;
  el.status.hidden = colours.length > 0;
}

/** Put the current surface into the viewport. Only the active mode draws. */
function draw() {
  if (!active || !viewport || !geometry || !maps) return;
  try {
    viewport.setSurface(geometry, maps, { ...settings }, {
      keepCamera: shownShape === geometry.shape,
    });
    shownShape = geometry.shape;
  } catch (error) {
    showError(`Preview failed: ${error.message}`);
    onStatus?.(`Preview failed: ${error.message}`);
  }
}

/** Change roughness, metalness, bump and invert on the shown surface. */
function preview() {
  if (active && shownShape) viewport.updateSurface({ ...settings });
}

function geometryKey(values) {
  return [values.shape, values.bump, values.repeat, values.invert].join('|');
}

async function fetchGeometry() {
  const request = ++geometryRequest;
  const key = geometryKey(settings);
  const query = new URLSearchParams({
    shape: settings.shape,
    bump: String(settings.bump),
    repeat: String(settings.repeat),
    invert: String(settings.invert),
  });
  requestedKey = key;
  geometryPending = true;

  try {
    const data = await readJson(
      `/api/uploads/${uploadId}/surface?${query}`,
      {},
      'Surface build',
    );
    if (request !== geometryRequest) return true;
    geometryPending = false;
    geometry = data;
    clearError();
    draw();
    notifyReady();
    return true;
  } catch (error) {
    if (request !== geometryRequest) return true;
    geometryPending = false;
    requestedKey = null;
    showError(error.message);
    onStatus?.(`Surface failed: ${error.message}`);
    return false;
  }
}

/** Fetch new geometry only when a geometry setting differs from the last request. */
function refreshGeometry() {
  if (geometryKey(settings) !== requestedKey) fetchGeometry();
}

/** Record one finished change and bring the surface up to date. */
function commit(label) {
  if (!settings) return;
  renderControls();
  preview();
  if (JSON.stringify(settings) !== JSON.stringify(history[historyIndex])) {
    history.splice(historyIndex + 1);
    history.push({ ...settings });
    historyIndex = history.length - 1;
    updateHistoryButtons();
    onStatus?.(label);
  }
  refreshGeometry();
}

function step(offset, word) {
  if (!active) return;
  const next = historyIndex + offset;
  if (next < 0 || next >= history.length) return;
  historyIndex = next;
  settings = { ...history[historyIndex] };
  renderControls();
  preview();
  refreshGeometry();
  updateHistoryButtons();
  onStatus?.(`${word} material change`);
}

function presetSettings(name) {
  return { ...DEFAULTS, ...material?.presets?.[name], preset: name, shape: settings.shape };
}

/** Drop the loaded material and make every older answer stale. */
function clear() {
  loadRequest += 1;
  geometryRequest += 1;
  loading = false;
  geometryPending = false;
  requestedKey = null;
  if (shownShape) viewport.clearModel();
  shownShape = null;
  if (maps) viewport.disposeSurfaceMaps(maps);
  maps = null;
  geometry = null;
  material = null;
  settings = null;
  uploadId = null;
  history.length = 0;
  historyIndex = -1;
  clearError();
  renderRecord();
  renderControls();
  el.status.textContent = 'Upload an image to see its colours.';
  updateHistoryButtons();
  notifyReady();
}

/** Load the maps of a material record, then its geometry. */
async function open(record, saved, request) {
  const loaded = viewport ? await viewport.loadSurfaceMaps(record.maps) : null;
  if (request !== loadRequest) {
    if (loaded) viewport.disposeSurfaceMaps(loaded);
    return true;
  }
  maps = loaded;
  material = record;
  loading = false;
  const preset = saved?.preset || record.default_preset || DEFAULTS.preset;
  settings = { ...DEFAULTS, ...record.presets?.[preset], preset, ...saved };
  history.push({ ...settings });
  historyIndex = 0;
  renderRecord();
  renderControls();
  updateHistoryButtons();
  const built = await fetchGeometry();
  if (built && request === loadRequest) onStatus?.('Material ready');
  return built;
}

async function start(id, saved, getRecord) {
  clear();
  const request = loadRequest;
  uploadId = id;
  loading = true;
  el.status.textContent = 'Making textures…';
  onStatus?.('Making textures…');
  try {
    const record = await getRecord();
    if (request !== loadRequest) return true;
    return await open(record, saved, request);
  } catch (error) {
    if (request !== loadRequest) return true;
    loading = false;
    el.status.textContent = 'No material.';
    showError(error.message || 'A texture map could not be loaded.');
    onStatus?.(`Material failed: ${error.message || 'a texture map could not be loaded'}`);
    return false;
  }
}

/** Make the material of an upload, unless it is already made or being made. */
function load(record) {
  if (!record?.id) return Promise.resolve(false);
  if (record.id === uploadId) {
    if (loading || geometryPending || geometry) return Promise.resolve(true);
    // Only the surface is missing. Keep the settings and their history.
    if (material && settings) return fetchGeometry();
  }
  return start(record.id, null, () =>
    readJson(`/api/uploads/${record.id}/material`, { method: 'POST' }, 'Material build'),
  );
}

/** Show a material that the server already has, with saved settings. */
function show(record, saved) {
  return start(record.upload_id, saved, async () => record);
}

function setActive(value) {
  active = Boolean(value);
  if (!active) {
    // The other mode takes the viewport over.
    shownShape = null;
    return;
  }
  draw();
  updateHistoryButtons();
}

function bindControls() {
  el.presets.forEach((button) => {
    button.addEventListener('click', () => {
      settings = presetSettings(button.dataset.preset);
      commit(`Preset: ${button.textContent}`);
    });
  });
  el.shapes.forEach((button) => {
    button.addEventListener('click', () => {
      settings = { ...settings, shape: button.dataset.shape };
      commit(`Shape: ${button.textContent}`);
    });
  });

  for (const [key, label] of SLIDERS) {
    el[key].addEventListener('input', () => {
      if (!settings) return;
      settings = { ...settings, [key]: Number(el[key].value) };
      renderControls();
      preview();
    });
    el[key].addEventListener('change', () => commit(`${label} change`));
  }

  el.invert.addEventListener('change', () => {
    settings = { ...settings, invert: el.invert.checked };
    commit('Invert bumps change');
  });
  el.reset.addEventListener('click', () => {
    settings = presetSettings(settings.preset);
    commit('Material reset');
  });
  el.undo?.addEventListener('click', () => step(-1, 'Undo:'));
  el.redo?.addEventListener('click', () => step(1, 'Redo:'));
}

export function setupMaterial({ viewport: target, onStatus: status, onReady: ready } = {}) {
  viewport = target || null;
  onStatus = status;
  onReady = ready;
  bindControls();
  renderRecord();
  renderControls();

  return {
    load,
    show,
    reset: clear,
    setActive,
    getSettings: () => (settings ? { ...settings } : null),
    getUploadId: () => uploadId,
  };
}
