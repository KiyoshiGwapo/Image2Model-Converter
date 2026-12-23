# Image3D Studio

Turn a photo into a 3D form in your browser. The main use is **Material
mode**: a photo of stone, wood or tile becomes a textured surface you can
preview, adjust, render and export. **Object mode** turns a photo of a single
object into an editable solid model.

The backend is Python (FastAPI). The 3D viewer runs in the browser (Three.js).
All data stays on your computer. No database is used and no AI model is
downloaded.

## Material mode

Use Material mode for a close, evenly lit photo of a surface. It is the
default mode.

1. Drop a PNG, JPG or WEBP photo of stone, wood or tile on **Source Image**.
2. The app reads the colours and builds four texture maps: base colour,
   height, normal and roughness.
3. Pick a preset (**Stone**, **Wood** or **Tile**) and a shape (**Slab**,
   **Ball** or **Cube**).
4. Adjust **Rough**, **Metal**, **Bump** and **Repeat**. Tick **Invert bumps**
   when light lines, such as white grout or light grain, should look deep.
   **Reset material** returns to the preset.
5. Preview the result in the viewport, then click **Render** for a PNG or
   **Export** for the files.

The colours and maps are listed in the left column. Click a map thumbnail to
open the PNG in a new tab.

Bumps are estimated from the light and dark areas of the photo. The depth is
not measured, so the real relief may differ. Use **Invert bumps** when light
lines should be the deep parts.

Material mode uses the same upload as Object mode, so the photo is saved
unchanged in `storage/uploads/<id>/`. The maps are saved in
`storage/textures/<id>/`:

```text
storage/textures/<id>/basecolor.png
storage/textures/<id>/height.png
storage/textures/<id>/normal.png
storage/textures/<id>/roughness.png
storage/textures/<id>/material.json    colours, size, map addresses and presets
```

Material API:

- `POST /api/uploads/<id>/material?force=false` - make the maps and colours
  (cached; `force=true` makes them again)
- `GET /api/uploads/<id>/material` - the saved record
- `GET /api/uploads/<id>/material/maps/<name>` - one map as PNG
  (`basecolor.png`, `height.png`, `normal.png` or `roughness.png`)
- `GET /api/uploads/<id>/surface?shape=&bump=&repeat=&invert=` - the surface
  geometry as JSON
- `POST /api/uploads/<id>/surface/render` - render the surface, returns 201.
  Body: the settings, plus optional `width`, `height` and `view`.
- `POST /api/uploads/<id>/surface/export` - write the export files, returns
  201. Body: the settings.

Material settings:

| Setting | Range | Meaning |
| --- | --- | --- |
| `preset` | stone, wood, tile | the preset that was picked |
| `shape` | slab, sphere, cube | the shape (default slab) |
| `roughness` | 0 - 1 | scales the roughness map |
| `metalness` | 0 - 1 | the metalness of the whole surface |
| `bump` | 0 - 1 | the depth of the relief and the normal strength |
| `repeat` | 1 - 6 | how often the texture repeats on each axis |
| `invert` | true or false | swaps high and low areas |

### Material exports

**Export** writes these files to `storage/exports/<id>/`:

```text
model.glb         binary glTF with the maps and the material values
model.gltf        JSON glTF with the maps inside the file
model.obj         Wavefront OBJ with texture coordinates and normals
model.mtl         the OBJ material file; it names the PNG maps
model.stl         binary STL: shape only, no texture
basecolor.png     colour map
normal.png        normal map, scaled by Bump and Invert
roughness.png     roughness map
height.png        height map, inverted when Invert is on
model.zip         all of the files above
export.json       the facts of the export
```

The OBJ file needs its `model.mtl` and the PNG maps to show the texture. Use
the **Everything in one ZIP file** download (`model.zip`) for OBJ, so all of
them stay together. STL has no texture.

### Material projects

**Save** keeps a material project with its image, its maps and its settings in
`storage/projects/<id>/`. The project list shows the kind, for example
`Material · Stone · <date>`. A saved material project keeps its settings but
not its undo history.

## Object mode

Object mode works on a photo of one object, usually on a plain background.
It builds a solid model with parts that you can select, colour and export.
The sections below describe Object mode.

## Upload an image

Drop a PNG, JPG or WEBP file on the **Source Image** box, or click it to browse.
The app checks the file extension, the real image content and the size limit
(25 MB by default). It saves the original file unchanged in
`storage/uploads/<id>/` and shows the preview and the image metadata.

Upload API:

- `POST /api/uploads` - form field `file`, returns 201 with the metadata
- `GET /api/uploads` - list the newest uploads
- `GET /api/uploads/<id>` - metadata of one upload
- `GET /api/uploads/<id>/file` - the saved original image

## Analyze an image

The analysis starts automatically after an upload. It needs no AI model and
no download. It separates the object from the background and splits the
object into components:

- A transparent image uses its alpha channel as the foreground.
- Another image uses the border colour as the background. Pixels far from
  that colour, in the CIELAB colour space, are the foreground.

Every component gets an id, a mask, an outline polygon, a colour, a size and
a position. The result is saved in `storage/uploads/<id>/analysis.json`.
Masks and an overlay image go to `storage/masks/<id>/`. The result is the
input for the 3D model step.

Analysis API:

- `POST /api/uploads/<id>/analyze` - run the analysis, or return the saved result
  (`force=true` runs it again, `max_components` sets the limit, default 12)
- `GET /api/uploads/<id>/analysis` - the saved result
- `GET /api/uploads/<id>/analysis/overlay` - the image with the regions drawn
- `GET /api/uploads/<id>/analysis/masks/<c01>` - the mask of one component

Limits: the analysis works on a copy of at most 768 pixels on the long side.
The uploaded file is never changed. Region sizes are reported in source
pixels too. The detection is a colour heuristic, not AI: photos with a busy
background are split badly, and the app says so in `warnings`.

## Build a 3D model

The app builds a model automatically after the analysis. Each component
becomes a solid part:

- a rounded front surface, lifted by a depth profile from the mask,
- a flat back surface, and
- a wall around the outline.

Every part is a closed mesh with vertices, triangles and normals. The model
is shown in the viewport and can be orbited. Use the **Depth** slider and
**Rebuild model** to change how thick the shape is.

A single image cannot show hidden sides, so the model is marked
`estimated`. Its size is relative, not measured. Storage:

```text
storage/generated_models/<id>/model.json     parts, colours, sizes
storage/generated_models/<id>/parts/p01.npz  vertices, faces, normals
```

Model API:

- `POST /api/uploads/<id>/model` - build a model (`depth` 0.05-1.5,
  `resolution` 24-160)
- `GET /api/uploads/<id>/model` - the newest model of an upload
- `GET /api/models/<id>` - model metadata
- `GET /api/models/<id>/parts/<p01>` - mesh data of one part

No AI model is used. The mesh comes from the analysed masks and is the same
for the same image and settings.

## Select and edit a part

Click a part in the viewport, or a row in the Components list. The selected
part gets an outline, and the Properties panel shows its facts and material:

- **Colour** sets the base colour.
- **Rough** and **Metal** set the roughness and the metalness.
- **Reset material** returns to the colour taken from the image.

Every finished edit goes into one history. **Undo** and **Redo** in the top
bar step through the edits of all parts. A new model (Replace image or
Rebuild model) starts a new history.

Material edits live in the browser until you save the project. **Save** keeps
them on disk.

## Save and open a project

The top bar has three project buttons:

- **New** clears the image, the analysis, the model and the edits.
- **Save** writes the project to the local storage folder. The first save asks
  for a name. Later saves use the same name and the same project. A new photo
  is a new project, so the next save asks for a name again.
- **Open** shows the saved projects. Click one to load it.

A project keeps everything it needs:

```text
storage/projects/<id>/project.json      name, dates, materials, selection, history
storage/projects/<id>/image.png         copy of the original image
storage/projects/<id>/analysis.json     copy of the image analysis
storage/projects/<id>/masks/*.png       component masks and overlay
storage/projects/<id>/model/model.json  copy of the model
storage/projects/<id>/model/parts/*.npz copy of the part meshes
```

Open makes new upload and model copies in `storage`, so the normal endpoints
serve them. The material edits, the selected part and the undo history come
back too. The camera view is not saved.

## Render the model

Click **Render** in the top bar. The server draws the model with the current
material values and saves a PNG image:

```text
storage/renders/<id>/render.png    the image, 1600 x 1200 pixels
storage/renders/<id>/render.json   model id, view, materials, time
```

The render is made on the CPU with NumPy. It uses the real vertices,
triangles and normals of every part, a perspective camera, a z-buffer, two
lights and the colour, roughness and metalness of each part. The view is the
same three-quarter view each time. The image has no shadows and no
reflections, so it looks simpler than a path-traced render.

The dialog shows the new image. **Open PNG** opens the file in a new browser
tab, and the list below shows the earlier renders. Click one to show it again.

Render API:

- `POST /api/uploads/<id>/render` - render the model, returns 201. Body:
  `model_id`, `materials`, `width`, `height`, `view` (default, front, back,
  left, right, top, bottom). Size: 128 to 2560 pixels each side, at most
  4,000,000 pixels.
- `GET /api/renders` - list the renders, newest first
- `GET /api/renders/<id>` - the saved facts of one render
- `GET /api/renders/<id>/image` - the PNG image

## Export the model

Click **Export** in the top bar. The server writes the model with the current
material values to the local storage folder in four formats:

```text
storage/exports/<id>/model.glb    binary glTF: geometry and materials
storage/exports/<id>/model.gltf   JSON glTF: the data sits inside the file
storage/exports/<id>/model.obj    Wavefront OBJ
storage/exports/<id>/model.mtl    the OBJ colour and material file
storage/exports/<id>/model.stl    binary STL: shape only
storage/exports/<id>/export.json  model id, dates, files, sizes, materials
```

The dialog lists every file with its size. Click **Download** to save one to
your computer. GLB and GLTF keep the colour, the roughness and the metalness
of each part. OBJ keeps the colour in the `model.mtl` sidecar file. The STL
format has no colours, so the STL file holds the shape only; the parts are
joined into one shell.

Export API:

- `POST /api/uploads/<id>/export` - write the files, returns 201. Body:
  `model_id` and `materials`.
- `GET /api/exports` - list the exports, newest first
- `GET /api/exports/<id>` - the saved facts of one export
- `GET /api/exports/<id>/files/<name>` - download one file

Project API:

- `POST /api/projects` - save a new project, returns 201
- `PUT /api/projects/<id>` - save over a project
- `GET /api/projects` - list the saved projects, newest first
- `GET /api/projects/<id>` - the saved project JSON
- `GET /api/projects/<id>/image` - the project image
- `POST /api/projects/<id>/open` - copy the project into storage and return it

## Requirements

- Windows 10 or 11 (Python 3.11 or newer), or Linux/macOS for development
- A browser with WebGL 2

## Install and run

**Windows, one click:** double-click `Start Image3D Studio.bat`. The first start
installs what the app needs, and the browser opens by itself. Close the black
window to stop the app.

By hand:

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS
pip install -r requirements.txt
python run.py
```

Open http://127.0.0.1:8000.

`run.py` reads a `.env` file in the project folder if there is one. Copy
`.env.example` to `.env` to change the port, the storage folder or the upload
limit. Variables that are already set in the environment are not replaced.

Full instructions: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Test

```bash
pip install -r requirements.txt
pytest backend/tests -q --basetemp="Temporary Files/pytest"
```

## Folder layout

```text
backend/      FastAPI app, API routes, feature modules, utilities, tests
frontend/     HTML, CSS, JavaScript and vendored Three.js
storage/      Uploads, projects, textures, masks, renders, exports (local data)
ai_models/    Optional AI model weights (not downloaded automatically)
docs/         Installation and developer documentation
run.py        Start script
```

## Notes and limits

- A single image cannot show hidden sides or true sizes. Object mode labels its
  geometry as estimated, not measured.
- Material bumps are estimated from light and dark areas. They are not a
  measured depth, and a flat photo gives a flat surface.
- Image analysis is a colour heuristic. It works well on plain backgrounds
  and product shots, and poorly on busy photos. No AI model is used.
- A model is an estimate from one view. The back is flat, and the depth is a
  guess. The app says so in the 3D Model panel.
- A project save copies the image and the model (or the maps, for material
  projects). A large image and many parts make a larger project folder.
- Opening a project adds new copies in `storage/uploads` and
  `storage/generated_models` (or `storage/textures`). The app does not delete
  old copies.
- The camera view and the panel layout are not part of a project.
- The STL format has no colours and no texture, so an STL file loses the
  material edits. Use GLB, GLTF or OBJ (with its ZIP files) when the colours
  or the texture must stay.
- A material project does not keep the undo history.
- The server listens on 127.0.0.1 only. Do not expose it to the internet.
