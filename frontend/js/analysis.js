/**
 * Image analysis: asks the backend to find the components of the upload,
 * then fills the Components panel and shows the region overlay.
 */

const el = {
  empty: document.getElementById('components-empty'),
  error: document.getElementById('analysis-error'),
  summary: document.getElementById('analysis-summary'),
  note: document.getElementById('analysis-note'),
  list: document.getElementById('component-list'),
  count: document.getElementById('component-count'),
  overlay: document.getElementById('analysis-overlay'),
  overlayToggle: document.getElementById('overlay-toggle'),
};

/** Number of the newest analysis. Older answers are dropped. */
let latest = 0;

function percent(value) {
  return `${(Number(value || 0) * 100).toFixed(1)}%`;
}

function showOverlay(on) {
  const show = Boolean(on) && Boolean(el.overlay && el.overlay.src);
  if (el.overlay) el.overlay.hidden = !show;
  if (el.overlayToggle) {
    el.overlayToggle.hidden = !el.overlay || !el.overlay.src;
    el.overlayToggle.classList.toggle('active', show);
    el.overlayToggle.textContent = show ? 'Hide regions' : 'Show regions';
  }
}

function clearError() {
  if (!el.error) return;
  el.error.hidden = true;
  el.error.textContent = '';
}

function showError(text) {
  if (!el.error) return;
  el.error.textContent = text;
  el.error.hidden = false;
}

function componentItem(component) {
  const item = document.createElement('li');
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'component-item';
  button.dataset.component = component.id;
  button.setAttribute('aria-pressed', 'false');
  button.title = `Select ${component.name}`;

  const swatch = document.createElement('span');
  swatch.className = 'component-swatch';
  swatch.style.background = component.colour;

  const text = document.createElement('span');
  text.className = 'component-text';

  const name = document.createElement('span');
  name.className = 'component-name';
  name.textContent = component.name;

  const meta = document.createElement('span');
  meta.className = 'component-meta';
  const box = component.bbox_source_px;
  meta.textContent = `${percent(component.area_ratio)} · ${box.width} × ${box.height} px · ${component.role}`;

  text.append(name, meta);

  const mask = document.createElement('img');
  mask.className = 'component-mask';
  mask.src = component.mask_url;
  mask.alt = `Mask of ${component.name}`;
  mask.loading = 'lazy';

  button.append(swatch, text, mask);
  item.append(button);
  return item;
}

function render(result) {
  const components = result.components || [];
  el.error.hidden = true;
  el.summary.hidden = false;
  el.summary.textContent =
    `${components.length} component${components.length === 1 ? '' : 's'} · ` +
    `${percent(result.foreground?.coverage)} of the image is foreground`;

  el.list.replaceChildren(...components.map(componentItem));
  el.list.hidden = components.length === 0;
  el.empty.hidden = components.length > 0;
  if (!components.length) {
    el.empty.querySelector('p').textContent = 'No components found.';
  }
  el.count.textContent = String(components.length);

  if (el.note) {
    const warnings = result.warnings || [];
    el.note.textContent = warnings.join(' ');
    el.note.hidden = warnings.length === 0;
  }

  if (result.overlay_url) {
    el.overlay.src = `${result.overlay_url}?t=${Date.now()}`;
    showOverlay(true);
  }
}

function reset() {
  latest += 1;
  clearError();
  if (el.summary) {
    el.summary.hidden = true;
    el.summary.textContent = '';
  }
  if (el.note) {
    el.note.hidden = true;
    el.note.textContent = '';
  }
  el.list.replaceChildren();
  el.list.hidden = true;
  el.count.textContent = '0';
  el.overlay.removeAttribute('src');
  el.overlay.hidden = true;
  el.overlayToggle.hidden = true;
  el.empty.hidden = false;
  el.empty.querySelector('p').textContent = 'No components yet.';
}

async function analyze(record, onStatus) {
  if (!record?.id) return;
  reset();
  const request = latest;
  el.empty.hidden = true;
  el.summary.hidden = false;
  el.summary.textContent = 'Analyzing image…';
  onStatus?.('Analyzing image…');

  try {
    const response = await fetch(`/api/uploads/${record.id}/analyze`, {
      method: 'POST',
      cache: 'no-store',
    });
    const data = await response.json().catch(() => ({}));
    if (request !== latest) return;
    if (!response.ok) {
      throw new Error(data.detail || `Analysis failed (HTTP ${response.status}).`);
    }
    render(data);
    const count = data.components?.length ?? 0;
    onStatus?.(`Analysis: ${count} component${count === 1 ? '' : 's'}`);
  } catch (error) {
    if (request !== latest) return;
    showError(error.message);
    el.summary.hidden = true;
    el.empty.hidden = false;
    el.empty.querySelector('p').textContent = 'Analysis failed.';
    el.count.textContent = '0';
    onStatus?.(`Analysis failed: ${error.message}`);
  }
}

export function setupAnalysis({ onStatus } = {}) {
  el.overlayToggle?.addEventListener('click', () => {
    showOverlay(el.overlay.hidden);
  });

  return {
    analyze: (record) => analyze(record, onStatus),
    show(result) {
      latest += 1;
      render(result);
    },
    reset,
  };
}
