/**
 * Projects: New, Open and Save in the top bar.
 *
 * Save writes the image and the work of the current mode (object or material)
 * to the local storage folder. Open reads a saved project back into the editor.
 * The editor decides what a project contains: this module only asks for a
 * snapshot and gives the opened data back.
 */

const el = {
  newButton: document.getElementById('new-project'),
  openButton: document.getElementById('open-project'),
  saveButton: document.getElementById('save-project'),
  name: document.getElementById('project-name'),
  saveDialog: document.getElementById('save-dialog'),
  saveForm: document.getElementById('save-form'),
  saveInput: document.getElementById('project-name-input'),
  saveError: document.getElementById('save-error'),
  saveCancel: document.getElementById('save-cancel'),
  openDialog: document.getElementById('open-dialog'),
  openList: document.getElementById('project-list'),
  openEmpty: document.getElementById('open-empty'),
  openError: document.getElementById('open-error'),
  openCancel: document.getElementById('open-cancel'),
};

let current = null;
let busy = false;
/** True while a project opens. A newer action of the user ends that open. */
let opening = false;
let openRequest = 0;
let hooks = {};

function setStatus(text) {
  hooks.onStatus?.(text);
}

function setCurrent(project) {
  current = project || null;
  if (el.name) el.name.textContent = current?.name || 'Untitled Project';
  if (el.saveButton) {
    el.saveButton.title = current
      ? `Save "${current.name}"`
      : 'Save the project to the local storage folder';
  }
}

function showError(target, text) {
  if (!target) return;
  target.textContent = text;
  target.hidden = false;
}

function clearError(target) {
  if (!target) return;
  target.hidden = true;
  target.textContent = '';
}

function snapshot() {
  const data = hooks.getSnapshot?.();
  if (!data?.uploadId) return null;
  if (data.kind === 'material' ? !data.settings : !data.modelId) return null;
  return data;
}

async function write(projectId, name, data) {
  const body = data.kind === 'material' ? {
    kind: 'material',
    name,
    upload_id: data.uploadId,
    settings: data.settings,
  } : {
    name,
    upload_id: data.uploadId,
    model_id: data.modelId,
    materials: data.materials || {},
    selected_part: data.selectedPart || null,
    history: data.history || [],
    history_index: data.historyIndex ?? -1,
  };
  const url = projectId ? `/api/projects/${projectId}` : '/api/projects';
  const response = await fetch(url, {
    method: projectId ? 'PUT' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((typeof result.detail === 'string' && result.detail) || `Save failed (HTTP ${response.status}).`);
  }
  return result;
}

async function save() {
  if (busy) return;
  const data = snapshot();
  if (!data) {
    setStatus('Upload an image and wait for the result before you save.');
    return;
  }
  // A project of the other kind is never overwritten: Save makes a new one.
  if (!current || current.kind !== data.kind) {
    openSaveDialog();
    return;
  }

  busy = true;
  setStatus('Saving project…');
  try {
    const project = await write(current.id, current.name, data);
    setCurrent({ ...project, kind: data.kind });
    setStatus(`Project saved: ${project.name}`);
  } catch (error) {
    setStatus(`Save failed: ${error.message}`);
  } finally {
    busy = false;
  }
}

function openSaveDialog() {
  clearError(el.saveError);
  if (el.saveInput) {
    const fallback = hooks.defaultName?.() || 'My Project';
    el.saveInput.value = fallback;
  }
  el.saveDialog?.showModal();
  el.saveInput?.focus();
  el.saveInput?.select();
}

async function submitSave(event) {
  event.preventDefault();
  const data = snapshot();
  if (!data) {
    showError(el.saveError, 'Upload an image and wait for the result before you save.');
    return;
  }
  const name = el.saveInput?.value.trim() || '';
  if (!name) {
    showError(el.saveError, 'Type a project name.');
    return;
  }

  busy = true;
  setStatus('Saving project…');
  try {
    const project = await write(null, name, data);
    setCurrent({ ...project, kind: data.kind });
    el.saveDialog?.close();
    setStatus(`Project saved: ${project.name}`);
  } catch (error) {
    showError(el.saveError, error.message);
    setStatus(`Save failed: ${error.message}`);
  } finally {
    busy = false;
  }
}

function projectRow(project) {
  const item = document.createElement('li');
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'project-item';
  button.dataset.project = project.id;

  const image = document.createElement('img');
  image.className = 'project-thumb';
  image.src = `${project.image_url}?t=${Date.now()}`;
  image.alt = '';
  image.loading = 'lazy';

  const text = document.createElement('span');
  text.className = 'project-text';

  const name = document.createElement('span');
  name.className = 'project-item-name';
  name.textContent = project.name;

  const meta = document.createElement('span');
  meta.className = 'project-item-meta';
  const when = project.updated_at ? new Date(project.updated_at).toLocaleString() : '';
  if (project.kind === 'material') {
    const preset = String(project.preset || '');
    meta.textContent = `Material · ${preset.charAt(0).toUpperCase()}${preset.slice(1)} · ${when}`;
  } else {
    meta.textContent = `${project.parts} part${project.parts === 1 ? '' : 's'} · ${Number(
      project.triangles || 0,
    ).toLocaleString()} triangles · ${when}`;
  }

  text.append(name, meta);
  button.append(image, text);
  item.append(button);
  return item;
}

async function loadProjects() {
  clearError(el.openError);
  if (el.openList) el.openList.replaceChildren();
  if (el.openEmpty) el.openEmpty.hidden = true;

  try {
    const response = await fetch('/api/projects', { cache: 'no-store' });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error((typeof data.detail === 'string' && data.detail) || `Could not list projects (HTTP ${response.status}).`);
    }
    const projects = data.projects || [];
    el.openList?.replaceChildren(...projects.map(projectRow));
    if (el.openEmpty) el.openEmpty.hidden = projects.length > 0;
    return projects;
  } catch (error) {
    showError(el.openError, error.message);
    return [];
  }
}

/** A newer action of the user: the project that still opens is dropped. */
function supersede() {
  openRequest += 1;
  if (!opening) return;
  opening = false;
  busy = false;
  el.openDialog?.close();
}

/** Forget the open project: the next Save asks for a name. */
function detach() {
  supersede();
  setCurrent(null);
}

async function openProject(projectId) {
  if ((busy && !opening) || !projectId) return;
  const request = ++openRequest;
  const isLatest = () => request === openRequest;
  busy = true;
  opening = true;
  setStatus('Opening project…');
  try {
    const response = await fetch(`/api/projects/${projectId}/open`, {
      method: 'POST',
      cache: 'no-store',
    });
    const data = await response.json().catch(() => ({}));
    if (!isLatest()) return;
    if (!response.ok) {
      throw new Error((typeof data.detail === 'string' && data.detail) || `Open failed (HTTP ${response.status}).`);
    }
    // The screen changes now, so a Save must not reach the earlier project.
    setCurrent(null);
    // false: the project is open, but its preview failed and says why.
    const shown = await hooks.applyProject?.(data, isLatest);
    if (!isLatest()) return;
    setCurrent({ ...data.project, kind: data.kind || 'object' });
    el.openDialog?.close();
    if (shown !== false) setStatus(`Project opened: ${data.project.name}`);
  } catch (error) {
    if (!isLatest()) return;
    showError(el.openError, error.message);
    setStatus(`Open failed: ${error.message}`);
  } finally {
    if (isLatest()) {
      busy = false;
      opening = false;
    }
  }
}

function startNewProject() {
  if (busy && !opening) return;
  supersede();
  hooks.resetWorkspace?.();
  setCurrent(null);
  setStatus('New project');
}

export function setupProjects(options = {}) {
  hooks = options;

  el.newButton?.addEventListener('click', startNewProject);
  el.saveButton?.addEventListener('click', save);
  el.openButton?.addEventListener('click', async () => {
    el.openDialog?.showModal();
    await loadProjects();
  });

  el.saveForm?.addEventListener('submit', submitSave);
  el.saveCancel?.addEventListener('click', () => el.saveDialog?.close());
  el.openCancel?.addEventListener('click', () => el.openDialog?.close());

  el.openList?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-project]');
    if (button) openProject(button.dataset.project);
  });

  setCurrent(null);

  return { save, loadProjects, supersede, detach };
}
