# PRD - Image3D Studio

## 1. Purpose

Upload a photo, get a 3D form from it, adjust it in the browser and export it. The main use is
materials: stone, wood and tile. All data stays on the user's computer.

The user's goal list of 2026-12-23:

- Upload stone, wood, or tile images.
- Extract colors and textures.
- Adjust roughness and material properties.
- Preview in Three.js.
- Export 3D assets.

## 2. Users

One person, on their own computer (user, 2026-12-23: "Only me"). No accounts and no roles.
It is the user's own project (user, 2026-12-23).

## 3. What is built

| Module | Status |
|--------|--------|
| Upload with checks and metadata | Built |
| Material mode: colours and texture maps | Built 2026-12-23 |
| Material mode: slab with relief, ball, cube | Built 2026-12-23 |
| Material mode: presets, sliders, invert, undo and redo | Built 2026-12-23 |
| Object mode: analysis, components, solid model | Built |
| Object mode: part selection, material edits, undo and redo | Built |
| 3D viewport with Three.js | Built |
| One-click start on Windows: `Start Image3D Studio.bat` | Built 2026-12-23 |
| Projects of both kinds: new, save, open | Built |
| PNG render on the CPU, both modes | Built |
| Export: GLB, GLTF, OBJ with MTL, STL; texture PNG files and a ZIP for materials | Built |

Backend tests cover every module. The frontend has no automated tests; it was checked by hand in a
browser on 2026-12-23.

## 4. Goals still open

None. The repository shows preparation for these, but they are not goals now:

- AI models for depth or segmentation (`ai_models/` folders, `IMAGE3D_AI_*` names).
- Depth maps (`storage/depth_maps/` exists and is not used).
- A packaged Windows app (a comment in `backend/config.py` names PyInstaller).
- Cleanup of old files in `storage/`: the app never deletes them.

## 5. Non-goals

- Measured depth or sizes. Bumps are estimated from light and dark areas.
- Automatic recognition of stone, wood or tile. The user picks the preset.
- True hidden sides in Object mode.
- Use over the internet: the server is for the local computer only.
- Shadows and reflections in the saved PNG render.

## 6. Success criteria

The goals in section 1 work. Technical baseline on 2026-12-23: 231 tests pass; colours and maps take about half a second for a
1200 x 900 photo; a 1600 x 1200 render takes about 6 seconds.

## 7. Inputs

| Input | Role |
|-------|------|
| One PNG, JPG or WEBP photo, 25 MB or less by default | Source of the colours, texture and shape |
| Preset and sliders (Material mode) | Roughness, metalness, bump, repeat, invert |
| Depth and part materials (Object mode) | Thickness and look of the parts |

Best for Material mode: a close, straight, evenly lit photo that fills the frame.
Best for Object mode: one object on a plain or transparent background.
