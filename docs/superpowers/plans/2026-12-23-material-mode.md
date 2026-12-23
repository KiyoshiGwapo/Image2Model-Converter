# Material Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** shipped 2026-12-23. Differences from this plan are in docs/MEMORY.md and docs/TASKS.md.

**Goal:** Turn a photo of stone, wood or tile into a textured, adjustable 3D surface that can be previewed, rendered, saved and exported.

**Architecture:** A new backend feature `material_maker` makes PNG maps from the photo and builds textured meshes (slab, sphere, cube) from settings, without saving a model. The browser shows the same mesh and maps in Three.js. Render, export and projects get a material variant next to the unchanged object variant.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic, NumPy, OpenCV, Pillow, Trimesh; plain JavaScript modules, Three.js r160 (vendored).

**Spec:** docs/superpowers/specs/2026-12-23-material-mode-design.md

## Global Constraints

- **Temporary files only in `Temporary Files/` in this project.** Never the system temp folder, `/tmp` or a scratchpad. Delete your own when done.
- **No git commit, no push, no branch change, no `git add`, no `git stash`, no `git checkout`.** Leave work in the working tree. "Commit" steps do not exist in this plan.
- Edit only the files your task owns. Other agents work in the same tree at the same time.
- No new Python or JavaScript packages. No AI model, no download, no request to another site.
- The present API and all existing tests keep working unchanged.
- Python: `.venv/Scripts/python`. Tests: `.venv/Scripts/python -m pytest <file> -q -p no:cacheprovider --basetemp="Temporary Files/pytest-tN"` with N = your task number. Run only your own test files plus the existing ones that your files can break; the controller runs the full suite. Run independent test files at the same time, each with its own `--basetemp`.
- Never read `.env`.
- Match the code style around you: type hints, short docstrings, plain English, British `colour`. JavaScript uses `textContent` and DOM elements, never `innerHTML`.
- Ids are checked with `^[0-9a-f]{32}$` before a path is built. JSON is written to a `.tmp` name, then renamed.
- UV origin is bottom-left (v goes up), as Trimesh, OBJ and Three.js `flipY` textures expect.

## Shared contract

**Settings** (JSON object, same names everywhere):

| Field | Type | Range | Meaning |
|---|---|---|---|
| `preset` | string | `stone`, `wood`, `tile` | which preset was picked |
| `shape` | string | `slab`, `sphere`, `cube` | default `slab` |
| `roughness` | float | 0-1 | multiplies the roughness map |
| `metalness` | float | 0-1 | uniform |
| `bump` | float | 0-1 | relief height and normal strength |
| `repeat` | int | 1-6 | texture repeats on each axis |
| `invert` | bool | | swaps high and low, for light grout or light grain |

**Presets** (shape `slab`, repeat 1, invert false, metalness 0.0):
stone roughness 0.9, bump 0.5; wood roughness 0.7, bump 0.25; tile roughness 0.35, bump 0.35. Default preset: stone.

**Endpoints** (prefix `/api`):

- `POST /uploads/{id}/material?force=false` -> 200 material record (cached)
- `GET /uploads/{id}/material` -> record, or 404 "This image has no material yet."
- `GET /uploads/{id}/material/maps/{name}` -> PNG; name is `basecolor.png`, `height.png`, `normal.png`, `roughness.png`
- `GET /uploads/{id}/surface?shape=&bump=&repeat=&invert=` -> geometry JSON
- `POST /uploads/{id}/surface/render` body = settings + optional `width`, `height`, `view` -> 201 render record
- `POST /uploads/{id}/surface/export` body = settings -> 201 export record

**Material record:** `{upload_id, version: 1, width, height, colours: [{colour: "#rrggbb", share: 0.42}], maps: {basecolor, height, normal, roughness} (URLs), presets: {stone: {...}, wood: {...}, tile: {...}}, default_preset: "stone", estimated: true, created_at, note}`

**Geometry JSON:** `{shape, vertices, normals, uvs, indices (flat lists), size: [x, y, z], statistics: {vertices, triangles}}`

**Repeat** is mirrored and stored in the UVs: UVs always stay in 0..1 and go 0->1->0. So there are no visible seams, and every 3D program shows it without special texture settings. A grid line must sit on every fold.

**Bump:** the slab top is displaced by `bump * 0.12 * height`. Slab vertex normals stay flat; `normal.png` is made for bump 1 and scaled by `bump` (negative when `invert`). Sphere and cube are not displaced.

## Review Focus

1. A photo with one flat colour: a flat surface with no noise, no crash (T1).
2. Light grout or light wood grain: `invert` really swaps the relief (T2, T5).
3. Very wide or tall photos (for example 2000 x 50): valid mesh with the photo's proportions (T2).
4. Uploading or changing the mode while the last build still runs: no old result on top of the new one (T4).
5. OBJ opened outside the app: it needs its MTL and PNG files, so a ZIP holds all of them (T5).

---

### Task 1: Colours, texture maps and the material API

**Files:** Create `backend/modules/material_maker/__init__.py`, `settings.py`, `maps.py`, `service.py` (same folder), `backend/api/material_routes.py`, `backend/tests/test_material.py`. Modify `backend/main.py` (register the router).

**Interfaces - produces:**

```python
# settings.py
class SurfaceSettings(BaseModel): ...            # the settings table above, with range checks; defaults = stone preset
PRESETS: dict[str, dict]                          # full settings for each preset
# maps.py
MAP_MAX_SIDE = 1024
@dataclass
class MaterialMaps: basecolor; height; normal; roughness (uint8 arrays: HxWx3, HxW, HxWx3, HxW); colours: list[dict]
def extract_maps(data: bytes) -> MaterialMaps     # ValueError on a bad image
def scale_normal_map(normal: np.ndarray, strength: float) -> np.ndarray   # x and y times strength, renormalised, uint8; negative inverts
# service.py
MATERIAL_NAME = "material.json"; MAP_NAMES = ("basecolor.png", "height.png", "normal.png", "roughness.png")
class MaterialNotFound(Exception); class MaterialError(Exception)
def make_material(upload_id: str, *, force: bool = False) -> dict
def load_material(upload_id: str) -> dict
def map_file(upload_id: str, name: str) -> Path
def load_map(upload_id: str, name: str) -> np.ndarray
def material_urls(upload_id: str) -> dict[str, str]
```

Files go to `storage/textures/<upload_id>/`. Map algorithm:

- Decode as in `image_analysis/preprocess.py` (EXIF turn, transparent on white); reuse `open_image`. Longest side at most 1024, never enlarge. Base colour is the photo itself.
- Height: CIELAB lightness (0-100), minus a Gaussian blur with sigma = long side / 8 (removes uneven light), light denoise, then `0.5 + (x - median) / max(p98 - p2, 10)`, clipped to 0-1. Bright is high.
- Normal: Sobel slope of the height, OpenGL style (green points up), flat = (128, 128, 255). Strength: a height step of 1.0 over 1 % of the long side gives a 45 degree slope.
- Roughness: `0.65 + 0.35 * (0.6 * s + 0.4 * (1 - L))` where s is the local standard deviation of the lightness (window about 1 % of the long side) divided by its 98th percentile (at least 2), and L is lightness 0-1. Values stay in 0.65-1.
- Colours: k-means with k = 6 in CIELAB on a copy of at most 128 px, fixed seed, merge clusters nearer than 6, sort by share, shares sum to 1.0 (+-0.01).

- [x] Write failing tests, run them, see them fail:
  - `test_flat_image_gives_flat_maps`: one colour in; height all 128 (+-1), normal all (128,128,255) (+-1), exactly one colour with share 1.0.
  - `test_tile_grout_is_lower_than_the_tile`: light tile, dark grout lines; mean height on the grout < mean height on the tiles - 40.
  - `test_colours_are_found_and_sorted`: 70/30 split of two colours; two entries, each within 6 RGB steps, shares 0.7 and 0.3 (+-0.03).
  - `test_same_image_gives_same_maps`: two runs are byte-identical.
  - `test_maps_are_limited_and_keep_proportions`: 3000x1500 in -> 1024x512 maps; 40x30 stays 40x30.
  - `test_normal_points_away_from_a_slope` : height rising to the right -> mean red < 128; height rising upwards -> mean green < 128.
  - `test_scale_normal_map`: strength 0 -> flat; -1 mirrors x and y around 128 (+-1).
  - `test_material_api_saves_and_serves_maps`: POST gives the record above, four PNG files are served, second POST has the same `created_at`, `force=true` a new one.
  - `test_material_unknown_ids_and_names_return_404`: unknown upload, material not made yet, map name `evil.png` and `..%2Fmaterial.json`.
  - `test_settings_ranges`: bump 1.1, repeat 0, repeat 7, shape `cone` are rejected.
- [x] Implement until they pass. Also run `test_health.py` and `test_upload.py`.

### Task 2: Textured surface geometry

**Files:** Create `backend/modules/material_maker/geometry.py`, `backend/tests/test_surface_geometry.py`. (The folder may already have files from Task 1; do not touch them. If `__init__.py` is missing, the import works without it.)

**Interfaces - produces:**

```python
SLAB_SIZE = 2.4; SLAB_THICKNESS = 0.24; RELIEF = 0.12; SPHERE_RADIUS = 1.1; CUBE_SIZE = 1.7; GRID = 128
@dataclass
class Surface: shape: str; vertices: (N,3) float32; normals: (N,3) float32; uvs: (N,2) float32; faces: (M,3) int32
    @property size -> list[float]
def fold(values: np.ndarray) -> np.ndarray        # triangle wave: 0->0, 1->1, 2->0, 3->1
def build_surface(shape: str, height: np.ndarray, *, bump: float, repeat: int, invert: bool = False) -> Surface   # ValueError for an unknown shape
```

- Slab: stands upright facing +z, centred in x and y, back at z = 0, front at `SLAB_THICKNESS + bump * RELIEF * h`. Long side 2.4, proportions of the height map. Grid: GRID cells on the long side, short side in proportion, both rounded up to a multiple of `repeat`, short side at least `max(4, repeat)`. Front and back are full grids; sides join the displaced front edge to the back. Side vertices are separate, with side normals; the side texture continues inwards from the edge (mirrored). Sample h bilinearly at the vertex UV; `invert` uses 1 - h.
- A photo with a ratio above 8:1 keeps its proportions, but the thickness must stay below the short side: use `min(SLAB_THICKNESS, short side / 2)` and scale the relief by the same factor.
- Sphere: longitude cells a multiple of `2 * repeat` (at least 64), latitude cells a multiple of `repeat` (at least 32); u folds `2 * repeat` times around, v folds `repeat` times; no zero-area triangles at the poles.
- Cube: 6 faces, each with its own UVs and a grid of `repeat` cells.
- All faces wind outwards. NumPy only, no Python loop over cells (one build takes less than 0.3 s).

- [x] Write failing tests, run them, see them fail:
  - `test_surfaces_are_closed_and_point_outwards` for the 3 shapes x repeat 1 and 3: load vertices and faces in Trimesh with `process=False`, `merge_vertices(merge_tex=True, merge_norm=True)`, then `is_watertight`, and `volume > 0`; mean dot of face normal and vertex normal > 0.8.
  - `test_uvs_stay_in_range_and_folds_sit_on_vertices`: 0 <= uv <= 1 for repeat 1-6; on the slab front, u reaches exactly 0 and 1 `repeat + 1` times along a row.
  - `test_uv_orientation`: slab, repeat 1: front vertex at top-left has uv (0, 1), bottom-right (1, 0). The height map's first row is the top.
  - `test_bump_moves_the_front_only`: random height map; bump 0 -> front flat at the thickness; bump 1 -> front z range close to 0.12; back stays at 0.
  - `test_invert_swaps_high_and_low`: half black, half white map; the higher half swaps.
  - `test_slab_keeps_photo_proportions`: 1000x500 -> size x = 2.4, y = 1.2; 2000x50 and 50x2000 give a closed mesh with thickness below the short side.
  - `test_unknown_shape_is_rejected`; `test_same_input_gives_same_mesh`.
- [x] Implement until they pass.

### Task 3: Surface in the Three.js viewport

**Files:** Create `frontend/js/three/surface.js`. Modify `frontend/js/viewport.js`.

**Interfaces - consumes:** geometry JSON and map URLs from the shared contract. **Produces** (methods of `Viewport`):

```js
async loadSurfaceMaps(urls)            // {basecolor, normal, roughness} -> opaque maps object; rejects when a file fails
setSurface(geometry, maps, settings, { keepCamera = false } = {})   // replaces model or surface; frames it unless keepCamera
updateSurface(settings)                // roughness, metalness, bump, invert at once, no new geometry
disposeSurfaceMaps(maps)
clearModel()                           // also removes a surface; never disposes maps
```

- `MeshStandardMaterial` with map (sRGB), normalMap and roughnessMap (linear), `normalScale` = `bump` (negative with invert) on both axes, anisotropy = the renderer's maximum. Textures use `flipY = true` (the default) and mipmaps.
- Add a soft studio environment so rough and shiny look different: build a small scene of light panels, make it once with `PMREMGenerator.fromScene`, and use it as `envMap` on the surface material only. Object mode must look the same as before.
- The surface stands on the grid (lowest point at y = 0), casts and receives shadows, and frames through the present `cameraRig.focus(box)`. Clicks on a surface select nothing and raise no error.
- Geometry and material are disposed on replace.

- [x] Implement. Check with `node --check` on a copy named `.mjs` in `Temporary Files/` if Node is installed, and re-read the diff. The controller tests it in a browser.

### Task 4: Material mode in the screen

**Files:** Create `frontend/js/material.js`. Modify `frontend/index.html`, `frontend/css/components.css`, `frontend/js/app.js`, `editor.js`, `render.js`, `export.js`, `project.js`. Do not touch `viewport.js` or `three/`.

**Interfaces - consumes:** Task 3's viewport methods, the shared contract, and for projects Task 6's contract. **Produces:** `setupMaterial({ viewport, onStatus, onReady })` -> `{ load(record), show(material, settings), reset(), setActive(bool), getSettings(), getMaterial(), getUploadId() }`.

- Switch at the top of the left column: two buttons **Material** (default) and **Object**, `aria-pressed`. Panels carry `data-mode="material"` or `"object"`; the other mode's panels are hidden. Source Image shows in both.
- Material mode, left: panel **Colours** (swatches with `#rrggbb` and percent) and panel **Texture maps** (4 thumbnails with names; a click opens the PNG in a new tab). Right: panel **Material** with preset buttons Stone, Wood, Tile; shape buttons Slab, Ball, Cube; sliders Rough, Metal, Bump (0-1, step 0.01, shown as percent) and Repeat (1-6); checkbox **Invert bumps** with the hint "Use this when light lines, such as white grout, stand out but should be deep."; button **Reset material** (back to the preset); the note "Bumps are estimated from light and dark areas of the photo."
- Flow after upload in Material mode: `POST material`, load maps, `GET surface`, `setSurface`. Rough, Metal, Bump and Invert act at once with `updateSurface`; when Bump, Invert, Repeat or Shape is committed (`change`), fetch new geometry with `keepCamera: true` (Shape: frame again).
- Every async step carries a request number; an answer that is not the newest is dropped, and its maps are disposed.
- Undo and Redo: material has its own history of settings (one entry for each committed change). `editor.js` gets `setActive(bool)`; only the active mode listens to the buttons and sets their disabled state.
- Mode change with an image loaded: show the other mode's result, and make it first if it does not exist. New resets both modes and keeps the chosen mode.
- `render.js` and `export.js`: replace the hooks `getModel`/`getMaterials` by `getRequest()` -> `{ url, body }` or `null`, and `setModel(model)` by `setReady(bool)`. Object bodies stay as they are now. Export list: labels for `zip` ("Everything in one ZIP file. Use this for OBJ.") and `png` ("Texture map"). Keep `window.image3d`, and add `material`.
- Projects: the snapshot has `kind`. Material body: `{kind: "material", name, upload_id, settings}`. Opening a project switches to its mode. The list row shows `Material · Stone · <date>` for material projects.
- Follow the present look: CSS variables, `.panel`, `.btn`, `.field`, `.meta-grid`. Hidden elements must really be hidden (`[hidden]` rules).

- [x] Implement, check syntax as in Task 3. The controller tests it in a browser.

### Task 5: Surface geometry, render and export API

**Files:** Create `backend/api/surface_routes.py`, `backend/modules/renderer/surface.py`, `backend/modules/exporter/surface.py`, `backend/tests/test_surface.py`. Modify `backend/main.py` (router), `backend/modules/exporter/service.py` (only `FILE_NAME_RE` and `MEDIA_TYPES`).

**Interfaces - consumes:** Tasks 1 and 2. `renderer/rasterizer.py` helpers `_camera`, `_project`, `_rasterise`, `background`, `_linear_to_srgb`, light constants: `_rasterise` interpolates any number of channels.

- Render: put perspective-correct UVs, normal and tangent frame through `_rasterise` as channels (attributes / depth, and 1 / depth), then shade all pixels at once: sample the base colour and roughness bilinearly, apply the normal map times `bump` (negative with invert), use the same lights, tone map and 2x supersampling as `rasterizer.render`. Give each triangle its own three vertices so that tangents do not cancel at mirrored folds. Same limits, folder and record as `renderer/service.py`, with `kind: "material"`, `model_id: null`, `parts: 1`, `settings`.
- Export files: `model.glb`, `model.gltf` (embedded), `model.obj`, `model.mtl`, `model.stl`, `basecolor.png`, `normal.png` (scaled by bump and invert), `roughness.png`, `height.png` (inverted when `invert`), `model.zip` with all of them. glTF: `baseColorTexture`, `normalTexture`, `metallicRoughnessTexture` with green = roughness, blue = 255; factors from the settings; vertex normals included. OBJ: `v`, `vt`, `vn`, `f a/a/a`. MTL: `map_Kd basecolor.png`, `norm normal.png`, `map_Pr roughness.png`, `Pr`, `Pm`. Record as in `exporter/service.py` with `kind: "material"`, `parts: 1`, `triangles`, `settings`.
- Errors: unknown upload 404; material not made yet -> make it (as the model build does with the analysis); out-of-range settings 422.
- Do not copy blocks from the two services: import their helpers.

- [x] Write failing tests, run them, see them fail: geometry endpoint matches the contract for 3 shapes and rejects `shape=cone`, `repeat=7`; the render of a red/blue half photo is mostly red left and blue right in the front view, and is not a flat image; rougher settings give a lower maximum highlight; the GLB loads in Trimesh with UVs in 0..1, a base colour image, a normal and a metallicRoughness texture, and the photo's top-left colour sits at the slab's top-left corner; the MTL names only files that exist in the ZIP; STL is closed after merging and has relief; every file downloads with 200 and `../export.json` gives 404; object exports and renders still pass (`test_export.py`, `test_render.py`).
- [x] Implement until they pass. A default 1600 x 1200 render takes less than 15 s; report the time.

### Task 6: Material projects

**Files:** Create `backend/modules/project_manager/material.py`, `backend/tests/test_material_projects.py`. Modify `backend/modules/project_manager/service.py`, `backend/api/project_routes.py`.

**Interfaces - consumes:** Task 1. **Contract:** `POST /projects` and `PUT /projects/{id}` accept `kind`: `"object"` (default, as now) or `"material"` with `{name, upload_id, settings}`; `model_id` is needed for `object` only (422 or 400 when missing). `POST /projects/{id}/open` returns `kind`; for material `{kind, project, upload, material, settings}`; for object the present answer plus `kind: "object"`. Summaries have `kind`, and `preset` for material. Old project files without `kind` are `object`.

- A material project folder holds `project.json`, the image, `textures/*.png` and `textures/material.json`. Open makes a new upload and copies the maps to `storage/textures/<new id>/` with corrected ids and URLs; it does not extract again. Saving over a project of the other kind works and leaves no old files.
- Share the present helpers (folder swap, image copy, name check) instead of copying them.

- [x] Write failing tests, run them, see them fail: save, list and open give back equal settings and byte-identical maps under a new upload id whose map URLs work; open still works after the original upload folder is gone; PUT keeps `created_at` and can change the kind; object save without `model_id` is rejected; a project file without `kind` opens as object; bad settings give 422.
- [x] Implement until they pass, with `test_projects.py`.

### Task 7: Settings file and user documentation

**Files:** Modify `run.py`, `README.md`, `docs/INSTALLATION.md`, `.env.example`, `backend/tests/test_health.py`.

- `.env` is documented but never loaded. In `run.py`, before `backend.config` is imported, call `load_dotenv(<project folder>/.env)` from `python-dotenv` (it comes with `uvicorn[standard]`; add `python-dotenv>=1.0` to `requirements.txt`). Real environment variables win. Test: a copy of the settings logic is not enough; run a subprocess in a folder in `tmp_path` or call a small function `load_env(path)` in `run.py` and check that a set variable is not overwritten.
- README and INSTALLATION: describe Material mode (upload, colours, maps, settings, preview, render, export, API) and Object mode; correct old statements ("Phase 4 will ..."); test command with `--basetemp="Temporary Files/pytest"`; say that bump depth is an estimate, that `invert` helps with light grout, that a material project does not keep the undo history, that STL has no texture, and that OBJ needs the ZIP.
