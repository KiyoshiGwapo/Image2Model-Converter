/**
 * Export: write the model with its current material values to GLB, GLTF, OBJ
 * and STL files in the local storage folder, then offer each file.
 */

const el = {
  button: document.getElementById('export-button'),
  dialog: document.getElementById('export-dialog'),
  list: document.getElementById('export-list'),
  meta: document.getElementById('export-meta'),
  error: document.getElementById('export-error'),
  close: document.getElementById('export-close'),
  again: document.getElementById('export-again'),
};

const FORMAT_INFO = {
  glb: { label: 'GLB', hint: 'One binary file. Keeps colours and materials.' },
  gltf: { label: 'GLTF', hint: 'One JSON file with the data inside. Keeps colours.' },
  obj: { label: 'OBJ', hint: 'With the model.mtl colour file.' },
  stl: { label: 'STL', hint: 'Shape only. The STL format has no colours.' },
  zip: { label: 'ZIP', hint: 'Everything in one ZIP file. Use this for OBJ.' },
  png: { label: 'PNG', hint: 'Texture map' },
};

let hooks = {};
let busy = false;
let hasModel = false;
/** Grows on reset, so an export of the old work does not open afterwards. */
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

function sizeText(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${bytes} bytes`;
}

function showFiles(exported) {
  const files = exported.files || [];
  if (!el.list) return;
  el.list.replaceChildren(
    ...files.map((file) => {
      const item = document.createElement('li');
      item.className = 'export-item';

      const text = document.createElement('span');
      text.className = 'export-text';
      const name = document.createElement('span');
      name.className = 'export-name';
      name.textContent = FORMAT_INFO[file.format]?.label || file.format.toUpperCase();
      const hint = document.createElement('span');
      hint.className = 'export-hint';
      const extra = FORMAT_INFO[file.format]?.hint ? ` · ${FORMAT_INFO[file.format].hint}` : '';
      hint.textContent = `${file.name} · ${sizeText(file.bytes)}${extra}`;
      text.append(name, hint);

      const link = document.createElement('a');
      link.className = 'btn btn-small';
      link.href = file.download_url;
      link.download = file.name;
      link.textContent = 'Download';

      item.append(text, link);
      return item;
    }),
  );

  if (el.meta) {
    el.meta.replaceChildren();
    for (const [label, value] of [
      ['Parts', String(exported.parts)],
      ['Triangles', Number(exported.triangles).toLocaleString()],
      ['Saved', exported.created_at ? new Date(exported.created_at).toLocaleString() : ''],
    ]) {
      const dt = document.createElement('dt');
      dt.textContent = label;
      const dd = document.createElement('dd');
      dd.textContent = value;
      el.meta.append(dt, dd);
    }
  }
}

async function exportNow() {
  if (busy) return null;
  const request = hooks.getRequest?.();
  if (!request) {
    setStatus('Upload an image and wait for the result before you export.');
    return null;
  }
  const started = session;

  busy = true;
  if (el.button) el.button.disabled = true;
  clearError();
  setStatus('Exporting model…');

  try {
    const response = await fetch(request.url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request.body),
      cache: 'no-store',
    });
    const exported = await response.json().catch(() => ({}));
    if (started !== session) return null;
    if (!response.ok) {
      throw new Error((typeof exported.detail === 'string' && exported.detail) || `Export failed (HTTP ${response.status}).`);
    }

    showFiles(exported);
    el.dialog?.showModal();
    setStatus(
      `Export saved: ${exported.files.length} files (${exported.formats.join(', ').toUpperCase()})`,
    );
    return exported;
  } catch (error) {
    if (started !== session) return null;
    showError(error.message);
    el.dialog?.showModal();
    setStatus(`Export failed: ${error.message}`);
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
      ? 'Export the model to GLB, GLTF, OBJ and STL files'
      : 'Upload an image before you export';
  }
}

function reset() {
  session += 1;
  setReady(false);
  el.list?.replaceChildren();
  el.meta?.replaceChildren();
  clearError();
}

export function setupExport(options = {}) {
  hooks = options;

  el.button?.addEventListener('click', exportNow);
  el.close?.addEventListener('click', () => el.dialog?.close());
  el.again?.addEventListener('click', exportNow);

  reset();
  return { exportNow, setReady, reset };
}
