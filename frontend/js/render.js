/**
 * Render: make a PNG image of the model with its current material values.
 *
 * The server renders the real triangles on the CPU and saves the image in the
 * local storage folder. The dialog shows the new image, a link to the file and
 * the earlier renders.
 */

const el = {
  button: document.getElementById('render-button'),
  dialog: document.getElementById('render-dialog'),
  image: document.getElementById('render-image'),
  meta: document.getElementById('render-meta'),
  error: document.getElementById('render-error'),
  close: document.getElementById('render-close'),
  again: document.getElementById('render-again'),
  open: document.getElementById('render-open'),
  list: document.getElementById('render-list'),
};

const WIDTH = 1600;
const HEIGHT = 1200;

let hooks = {};
let busy = false;
let hasModel = false;
/** Grows on reset, so a render of the old work does not open afterwards. */
let session = 0;

function setStatus(text) {
  hooks.onStatus?.(text);
}

function showError(text) {
  if (!el.error) return;
  el.error.textContent = text;
  el.error.hidden = false;
}

function clearError() {
  if (!el.error) return;
  el.error.hidden = true;
  el.error.textContent = '';
}

function stamp() {
  return Date.now();
}

function renderRows(renders) {
  if (!el.list) return;
  if (!renders.length) {
    const item = document.createElement('li');
    item.className = 'render-empty';
    item.textContent = 'No earlier renders yet.';
    el.list.replaceChildren(item);
    return;
  }

  el.list.replaceChildren(
    ...renders.map((render) => {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'render-item';
      button.dataset.render = render.id;

      const image = document.createElement('img');
      image.className = 'render-thumb';
      image.src = `${render.image_url}?t=${stamp()}`;
      image.alt = '';
      image.loading = 'lazy';

      const text = document.createElement('span');
      text.className = 'render-text';
      const title = document.createElement('span');
      title.className = 'render-item-name';
      title.textContent = `${render.width} × ${render.height} · ${render.view}`;
      const meta = document.createElement('span');
      meta.className = 'render-item-meta';
      const when = render.created_at ? new Date(render.created_at).toLocaleString() : '';
      meta.textContent = `${render.triangles.toLocaleString()} triangles · ${when}`;
      text.append(title, meta);

      button.append(image, text);
      item.append(button);
      return item;
    }),
  );
}

async function loadList() {
  try {
    const response = await fetch('/api/renders', { cache: 'no-store' });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) return;
    renderRows(data.renders || []);
  } catch {
    // The list is a convenience. The new render still shows.
  }
}

function showRender(render) {
  if (el.image) {
    el.image.src = `${render.image_url}?t=${stamp()}`;
    el.image.alt = `Rendered model, ${render.width} × ${render.height}, ${render.view} view`;
  }
  if (el.open) {
    el.open.href = render.image_url;
    el.open.download = `render-${render.id.slice(0, 8)}.png`;
  }
  if (el.meta) {
    const when = render.created_at ? new Date(render.created_at).toLocaleString() : '';
    const rows = [
      ['Size', `${render.width} × ${render.height}`],
      ['View', render.view],
      ['Parts', String(render.parts)],
      ['Time', `${(render.duration_ms / 1000).toFixed(1)} s`],
      ['Saved', when],
    ];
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
}

async function renderNow() {
  if (busy) return null;
  const request = hooks.getRequest?.();
  if (!request) {
    setStatus('Upload an image and wait for the result before you render.');
    return null;
  }
  const started = session;

  busy = true;
  if (el.button) el.button.disabled = true;
  clearError();
  setStatus('Rendering model…');

  try {
    const body = { ...request.body, width: WIDTH, height: HEIGHT, view: 'default' };
    const response = await fetch(request.url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      cache: 'no-store',
    });
    const render = await response.json().catch(() => ({}));
    if (started !== session) return null;
    if (!response.ok) {
      throw new Error((typeof render.detail === 'string' && render.detail) || `Render failed (HTTP ${response.status}).`);
    }

    showRender(render);
    el.dialog?.showModal();
    await loadList();
    setStatus(
      `Render saved: ${render.width} × ${render.height} PNG · ${render.duration_ms} ms`,
    );
    return render;
  } catch (error) {
    if (started !== session) return null;
    showError(error.message);
    el.dialog?.showModal();
    setStatus(`Render failed: ${error.message}`);
    return null;
  } finally {
    busy = false;
    if (el.button) el.button.disabled = !hasModel;
  }
}

function setReady(ready) {
  hasModel = Boolean(ready);
  if (el.button) {
    el.button.disabled = busy || !hasModel;
    el.button.title = hasModel
      ? 'Render the model with its materials to a PNG image'
      : 'Upload an image before you render';
  }
}

function reset() {
  session += 1;
  setReady(false);
  if (el.image) el.image.removeAttribute('src');
  if (el.meta) el.meta.replaceChildren();
  if (el.list) el.list.replaceChildren();
  clearError();
}

export function setupRender(options = {}) {
  hooks = options;

  el.button?.addEventListener('click', renderNow);
  el.close?.addEventListener('click', () => el.dialog?.close());
  el.again?.addEventListener('click', renderNow);

  el.list?.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-render]');
    if (!button) return;
    try {
      const response = await fetch(`/api/renders/${button.dataset.render}`, {
        cache: 'no-store',
      });
      const render = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error((typeof render.detail === 'string' && render.detail) || 'Render not found.');
      showRender(render);
      setStatus(`Render opened: ${render.width} × ${render.height} PNG`);
    } catch (error) {
      showError(error.message);
    }
  });

  reset();
  return { renderNow, setReady, reset };
}
