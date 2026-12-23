# ARCHITECTURE - Image3D Studio

## Overview

```text
Browser (frontend/)                  Python server (backend/)              Disk
index.html, js/, Three.js  --HTTP--> FastAPI on 127.0.0.1:8000  --files--> storage/
                                     /api/*  routes -> modules
                                     /*      static frontend
```

There is no database and no external system. One command starts everything: `python run.py`.
On Windows, `Start Image3D Studio.bat` does the setup and runs that command.

| Part | Technology | Port |
|------|------------|------|
| Backend and API | FastAPI, Uvicorn | 8000 (`IMAGE3D_PORT`) |
| Frontend | HTML, CSS, JavaScript modules | same server |
| 3D view | Three.js r160, vendored; needs WebGL 2 | - |
| Image work | Pillow, NumPy, OpenCV | - |
| Mesh and export | Trimesh, NumPy | - |
| Data | JSON, PNG, NPZ and export files in `storage/` | - |

## Two modes

```text
Material: upload -> texture maps and colours -> surface from settings -> preview, render, export
Object:   upload -> analysis (components)    -> model with parts      -> preview, render, export
```

In Material mode the settings are the source of truth. The mesh is made from them when it is needed,
and it is not saved. In Object mode every build saves a model.

## Backend layers

1. `run.py` loads `.env` (real environment variables win), then starts Uvicorn.
2. `backend/main.py` builds the app, adds CORS, the error handler, the routers and the frontend. The
   frontend is mounted last, so API routes win.
3. `backend/api/*_routes.py` checks input with Pydantic and turns module errors into 400, 404 or 413.
   Pydantic answers 422 for bad values.
4. `backend/modules/<feature>/` holds the logic and its files. Services raise their own exceptions and
   know nothing about HTTP.
5. `backend/utils/` owns the storage folders, logging and hardware facts.
6. `backend/config.py` holds paths and settings.

## Modules

| Module | Does | Writes to |
|--------|------|-----------|
| `image_upload` | checks and saves the original image | `uploads/` |
| `material_maker` | colours, texture maps, presets, surface geometry | `textures/` |
| `image_analysis` | finds foreground and components, no AI | `uploads/`, `masks/` |
| `model_builder` | makes one closed mesh for each component | `generated_models/` |
| `project_manager` | saves and opens projects of both kinds | `projects/`; open also makes new copies |
| `renderer` | draws to PNG on the CPU: `service.py` object, `surface.py` material | `renders/` |
| `exporter` | writes 3D files: `service.py` object, `surface.py` material | `exports/` |

## Endpoints

All paths start with `/api`.

| Method and path | Does |
|-----------------|------|
| `GET /health` | app, storage and computer facts, upload limit |
| `POST /uploads` | save one image (form field `file`) |
| `GET /uploads` | newest uploads |
| `GET /uploads/{id}` | metadata |
| `GET /uploads/{id}/file` | original image |
| `POST /uploads/{id}/material` | make the maps and colours, or return the saved ones; option `force` |
| `GET /uploads/{id}/material` | saved material record |
| `GET /uploads/{id}/material/maps/{name}` | one texture map |
| `GET /uploads/{id}/surface` | surface mesh; options `shape`, `bump`, `repeat`, `invert` |
| `POST /uploads/{id}/surface/render` | PNG of the surface |
| `POST /uploads/{id}/surface/export` | 3D files of the surface |
| `POST /uploads/{id}/analyze` | analyse; options `force`, `max_components` (1-30, default 12) |
| `GET /uploads/{id}/analysis` | saved analysis |
| `GET /uploads/{id}/analysis/overlay` | image with regions drawn |
| `GET /uploads/{id}/analysis/masks/{cid}` | mask of one component |
| `POST /uploads/{id}/model` | build; options `depth` (0.05-1.5), `resolution` (24-160) |
| `GET /uploads/{id}/model` | newest model of the upload |
| `GET /models/{id}` | model metadata |
| `GET /models/{id}/parts/{pid}` | vertices, triangles, normals |
| `POST /uploads/{id}/render` | PNG of the model |
| `POST /uploads/{id}/export` | 3D files of the model |
| `POST /projects` | save a new project; `kind` is `object` (default) or `material` |
| `PUT /projects/{id}` | save over a project |
| `GET /projects` | list projects |
| `GET /projects/{id}` | project JSON |
| `GET /projects/{id}/image` | project image |
| `POST /projects/{id}/open` | copy into storage and return the editor state |
| `GET /renders`, `/renders/{id}`, `/renders/{id}/image` | list, facts, PNG |
| `GET /exports`, `/exports/{id}`, `/exports/{id}/files/{name}` | list, facts, download |

There are no delete endpoints. FastAPI also serves its own API page at `/docs`.

## How a material is made

- Maps have at most 1024 pixels on the long side. The base colour map is the photo itself.
- **Height**: lightness without the large light and shadow areas. Bright is high; `invert` swaps it.
- **Normal**: slope of the height map, OpenGL style (green points up).
- **Roughness**: rougher where the photo is dark or has fine detail. The slider multiplies it.
- **Colours**: up to 6 groups (k-means in CIELAB with a fixed seed).
- **Slab**: front displaced by `bump * 0.12 * height`; closed mesh; proportions of the photo.
- **Ball and cube**: smooth shapes; bumps come from the normal map only.
- **Repeat** is mirrored and stored in the UVs, so there are no seams and any 3D program shows it.

The same photo and settings give the same result.

## Frontend

`js/app.js` creates the feature modules and connects them with callbacks. The modules do not import
each other. `viewport.js` owns the Three.js scene through the files in `js/three/`. Request numbers
drop old answers when the user uploads again, changes the mode or opens a project.

## Security

Local use only, no login. Details: [SECURITY.md](SECURITY.md).

## Who changed what (audit)

There is no audit log, because there is one user. Records keep their creation time. A project also has
`updated_at`; an Object project keeps its undo history (at most 200 entries).

## Time

Files store UTC in ISO format. The browser shows local time. Server log lines use the local clock.

## Data rules

- An id is 32 lowercase hex characters. It is checked before it is used in a path.
- The original upload is never changed or encoded again.
- JSON records are written to a temporary name first, then renamed.
- A project save builds a full new folder, then swaps it with the old one under a lock. The lock works
  inside one server process, so run one server for one storage folder.
- Analysis and material maps are cached for each upload. Every render and export makes a new folder.
- An Object model is 2.4 units on its longer side. Sizes are relative.
- Default object material: roughness 0.45, metalness 0.05. The values are set in the renderer, the
  exporter, `render_routes.py` and the frontend, so change them together.

## Decisions still open

- When and how to delete old files in `storage/`.
- Whether AI models are added, and which.
