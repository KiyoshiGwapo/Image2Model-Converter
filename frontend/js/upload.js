/**
 * Image upload: drag and drop, browse, preview and metadata.
 *
 * The browser does a quick check first (extension, size). The backend is the
 * authority: it reads the real image content and saves the original file.
 */

const ALLOWED_EXTENSIONS = ['png', 'jpg', 'jpeg', 'webp'];

const el = {
  dropzone: document.getElementById('dropzone'),
  input: document.getElementById('file-input'),
  error: document.getElementById('upload-error'),
  result: document.getElementById('image-result'),
  preview: document.getElementById('image-preview'),
  meta: document.getElementById('image-meta'),
  replace: document.getElementById('replace-image'),
  limitHint: document.getElementById('upload-limit'),
};

let maxUploadMb = 25;
let busy = false;

export function setMaxUploadMb(value) {
  if (Number.isFinite(value) && value > 0) {
    maxUploadMb = value;
    if (el.limitHint) el.limitHint.textContent = `PNG, JPG or WEBP · up to ${maxUploadMb} MB`;
  }
}

function showError(text) {
  el.error.textContent = text;
  el.error.hidden = false;
}

function clearError() {
  el.error.hidden = true;
  el.error.textContent = '';
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function metaRows(record) {
  const rows = [
    ['Name', record.original_filename],
    ['Type', `${record.format}${record.has_alpha ? ' · alpha' : ''}`],
    ['Size', `${record.width} × ${record.height} px`],
    ['File', formatBytes(record.file_size)],
    ['Uploaded', new Date(record.uploaded_at).toLocaleString()],
  ];
  if (record.is_animated) rows.push(['Frames', 'Animated']);
  if (record.extension_mismatch) rows.push(['Note', 'Extension did not match the content']);
  rows.push(['SHA-256', `${record.sha256.slice(0, 12)}…`]);
  return rows;
}

function renderRecord(record) {
  el.preview.src = `${record.file_url}?t=${Date.now()}`;
  el.preview.alt = `Preview of ${record.original_filename}`;
  el.meta.replaceChildren(
    ...metaRows(record).flatMap(([label, value]) => {
      const dt = document.createElement('dt');
      dt.textContent = label;
      const dd = document.createElement('dd');
      dd.textContent = value;
      if (label === 'Name' || label === 'SHA-256') dd.title = String(value);
      return [dt, dd];
    }),
  );
  el.result.hidden = false;
  el.dropzone.hidden = true;
  el.result.dataset.uploadId = record.id;
}

function clientCheck(file) {
  const extension = file.name.includes('.')
    ? file.name.split('.').pop().toLowerCase()
    : '';
  if (!ALLOWED_EXTENSIONS.includes(extension)) {
    return 'Unsupported file type. Use a PNG, JPG or WEBP image.';
  }
  if (file.size > maxUploadMb * 1024 * 1024) {
    return `The file is larger than the ${maxUploadMb} MB limit.`;
  }
  if (file.size === 0) {
    return 'The file is empty.';
  }
  return null;
}

async function upload(file, onStatus, onUploaded) {
  if (busy) return;
  clearError();

  const problem = clientCheck(file);
  if (problem) {
    showError(problem);
    onStatus?.('Upload rejected');
    return;
  }

  busy = true;
  el.dropzone.classList.add('busy');
  onStatus?.(`Uploading ${file.name}…`);

  const body = new FormData();
  body.append('file', file, file.name);

  try {
    const response = await fetch('/api/uploads', { method: 'POST', body });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.detail || `Upload failed (HTTP ${response.status}).`);
    }
    renderRecord(data);
    onUploaded?.(data);
    onStatus?.(
      `Image ready: ${data.original_filename} · ${data.width} × ${data.height} · ${formatBytes(data.file_size)}`,
    );
  } catch (error) {
    showError(error.message);
    onStatus?.(`Upload failed: ${error.message}`);
  } finally {
    busy = false;
    el.dropzone.classList.remove('busy');
  }
}

function openBrowser() {
  if (!busy) el.input.click();
}

function reset() {
  clearError();
  if (!el.result) return;
  el.result.hidden = true;
  delete el.result.dataset.uploadId;
  el.preview?.removeAttribute('src');
  el.meta?.replaceChildren();
  if (el.dropzone) el.dropzone.hidden = false;
}

export function setupUploader({ onStatus, onUploaded } = {}) {
  if (!el.dropzone || !el.input) return {};

  el.dropzone.addEventListener('click', openBrowser);
  el.dropzone.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openBrowser();
    }
  });

  el.input.addEventListener('change', () => {
    const file = el.input.files?.[0];
    if (file) upload(file, onStatus, onUploaded);
    el.input.value = '';
  });

  el.replace?.addEventListener('click', openBrowser);

  ['dragenter', 'dragover'].forEach((type) => {
    el.dropzone.addEventListener(type, (event) => {
      event.preventDefault();
      event.stopPropagation();
      el.dropzone.classList.add('dragging');
    });
  });

  ['dragleave', 'dragend'].forEach((type) => {
    el.dropzone.addEventListener(type, () => el.dropzone.classList.remove('dragging'));
  });

  el.dropzone.addEventListener('drop', (event) => {
    event.preventDefault();
    event.stopPropagation();
    el.dropzone.classList.remove('dragging');
    const file = event.dataTransfer?.files?.[0];
    if (file) upload(file, onStatus, onUploaded);
  });

  // Stop the browser from opening a file when it is dropped outside the box.
  ['dragover', 'drop'].forEach((type) => {
    window.addEventListener(type, (event) => event.preventDefault());
  });

  return {
    show(record) {
      clearError();
      renderRecord(record);
    },
    reset,
  };
}
