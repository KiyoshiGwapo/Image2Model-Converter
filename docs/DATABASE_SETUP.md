# Database setup

**Image3D Studio has no database.** There is no server to install, no database user and no script to
run. All data is stored as files in `storage/`. This page describes that storage.

## Folders

The app creates the folders at startup. Each item has its own folder, named with a random id of 32
hex characters.

| Folder | Holds | Can be made again? |
|--------|-------|--------------------|
| `uploads/<id>/` | original photo, `metadata.json`, `analysis.json` | No (original photo) |
| `textures/<upload id>/` | `basecolor.png`, `height.png`, `normal.png`, `roughness.png`, `material.json` | Yes, from the upload |
| `masks/<upload id>/` | component masks, `overlay.png` | Yes, from the upload |
| `generated_models/<id>/` | `model.json`, `parts/p01.npz` | Yes, from the upload |
| `projects/<id>/` | `project.json`, the photo, and the maps or the model | **No** |
| `renders/<id>/` | `render.png`, `render.json` | Yes |
| `exports/<id>/` | model files, texture files, `model.zip`, `export.json` | Yes |
| `depth_maps/` | not used | - |

A saved project is complete: it has its own copy of everything, so it opens even when the upload is
gone.

## Tell the backend where the storage is

Set `IMAGE3D_STORAGE_DIR` in `.env` (see `.env.example`). Without it the app uses `storage/` in the
project folder. Restart the app after a change. The app does not move existing files.

## Back up and restore

1. Stop the app.
2. Copy `storage/projects/` to a safe place. Copy the whole `storage/` folder to keep everything.
3. To restore, stop the app and copy the folder back.

`storage/` is not in git, so a git push is not a backup of your projects.

## Free disk space

The app never deletes old files. With the app stopped you can empty `renders/`, `exports/`,
`textures/`, `masks/`, `generated_models/` and `uploads/`. Saved projects still open.
**Do not empty `projects/`.** AI agents need the user's permission before they delete anything here.

## Unfinished saves

A save builds `<id>.<random>.tmp` and moves the old project to `<id>.old` for a moment. After a crash
the app puts a lone `<id>.old` back by itself. A leftover `.tmp` folder is not a project and may be
deleted while the app is stopped.

## Check

Open http://127.0.0.1:8000/api/health. Every entry under `storage` must be `true`.

## Changes to the file format

`project.json` has a `version` field, now 1. Files without `kind` are Object projects. A change must
still read the old files, with a test for it.
