/**
 * 3D model: builds a real mesh on the server, loads the part data and hands
 * it to the viewport. A saved project loads its model the same way, without
 * a new build.
 */

const el = {
  status: document.getElementById('model-status'),
  depth: document.getElementById('model-depth'),
  depthValue: document.getElementById('model-depth-value'),
  rebuild: document.getElementById('rebuild-model'),
};

const RESOLUTION = 96;

let currentRecord = null;
let metadata = null;
/** Number of the newest build or load. Older answers are dropped. */
let latest = 0;
let onStatus = null;
let onModel = null;

function depthFactor() {
  const value = Number(el.depth?.value ?? 35);
  return Math.min(1.5, Math.max(0.05, value / 100));
}

function showDepth() {
  if (el.depthValue && el.depth) el.depthValue.textContent = `${el.depth.value}%`;
}

function setDepth(value) {
  if (!el.depth || !Number.isFinite(Number(value))) return;
  const percent = Math.round(Number(value) * 100);
  el.depth.value = String(Math.min(100, Math.max(10, percent)));
  showDepth();
}

function describe(model) {
  const stats = model.statistics || {};
  if (el.status) {
    el.status.textContent =
      `${stats.parts || 0} part${stats.parts === 1 ? '' : 's'} · ` +
      `${(stats.triangles || 0).toLocaleString()} triangles · ` +
      `depth ${Math.round((model.depth || 0) * 100)}%`;
  }
  onStatus?.(
    `Model ready: ${stats.parts || 0} parts · ${(stats.triangles || 0).toLocaleString()} triangles`,
  );
}

async function fetchParts(model) {
  const parts = {};
  await Promise.all(
    (model.parts || []).map(async (part) => {
      const response = await fetch(part.geometry_url, { cache: 'no-store' });
      if (!response.ok) throw new Error(`Part ${part.id} could not be loaded.`);
      parts[part.id] = await response.json();
    }),
  );
  return parts;
}

async function build(record) {
  if (!record?.id) return null;
  const request = ++latest;
  currentRecord = record;
  if (el.rebuild) el.rebuild.disabled = true;
  if (el.status) el.status.textContent = 'Building 3D model…';
  onStatus?.('Building 3D model…');

  try {
    const query = new URLSearchParams({
      depth: depthFactor().toFixed(2),
      resolution: String(RESOLUTION),
    });
    const response = await fetch(`/api/uploads/${record.id}/model?${query}`, {
      method: 'POST',
      cache: 'no-store',
    });
    const model = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(model.detail || `Model build failed (HTTP ${response.status}).`);
    }

    const parts = await fetchParts(model);
    if (request !== latest) return null;
    metadata = model;
    onModel?.({ model, parts });
    describe(model);
    return model;
  } catch (error) {
    if (request !== latest) return null;
    if (el.status) el.status.textContent = `Model failed: ${error.message}`;
    onStatus?.(`Model failed: ${error.message}`);
    return null;
  } finally {
    if (el.rebuild && request === latest) el.rebuild.disabled = false;
  }
}

async function loadExisting(model) {
  if (!model?.parts) return null;
  const request = ++latest;
  metadata = model;
  currentRecord = { id: model.upload_id };
  if (el.rebuild) el.rebuild.disabled = true;
  if (el.status) el.status.textContent = 'Loading model…';
  try {
    setDepth(model.depth);
    const parts = await fetchParts(model);
    if (request !== latest) return null;
    onModel?.({ model, parts });
    describe(model);
    return model;
  } catch (error) {
    if (request !== latest) return null;
    if (el.status) el.status.textContent = `Model failed: ${error.message}`;
    onStatus?.(`Model failed: ${error.message}`);
    return null;
  } finally {
    if (el.rebuild && request === latest) el.rebuild.disabled = false;
  }
}

/** Drop the build that still runs. */
function cancel() {
  latest += 1;
}

function reset() {
  cancel();
  currentRecord = null;
  metadata = null;
  if (el.status) el.status.textContent = 'Upload an image to build a model.';
  if (el.rebuild) el.rebuild.disabled = true;
}

export function setupModel({ onStatus: status, onModel: built } = {}) {
  onStatus = status;
  onModel = built;

  el.depth?.addEventListener('input', showDepth);
  el.rebuild?.addEventListener('click', () => {
    if (currentRecord) build(currentRecord);
    else if (metadata) loadExisting(metadata);
  });
  showDepth();

  return {
    build,
    loadExisting,
    reset,
    cancel,
    setDepth,
    getModel: () => metadata,
  };
}
