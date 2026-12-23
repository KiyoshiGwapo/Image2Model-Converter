# Material mode - design

Date: 2026-12-23. Status: approved by the user ("finish this project bro make it now").

## Intent

Upload a photo of stone, wood or tile, get its colours and texture, adjust the material, see it in
3D and export it. For one user on their own computer.

Today such a photo becomes one plain-coloured block, because the app looks for an object on a
background and never uses the photo as a texture.

## Goals

1. Upload stone, wood or tile images (exists).
2. Extract the main colours (5 to 6) and the texture maps.
3. Adjust roughness, metalness, bump strength and texture repeat; presets Stone, Wood, Tile.
4. Preview in Three.js on a slab with real relief, a ball and a cube.
5. Export GLB, GLTF and OBJ with the texture, STL with the shape, and the maps as PNG files.

## Non-goals

- No AI model and no download. Depth from one photo is an estimate, and the app says so.
- No measured sizes. No automatic stone/wood/tile recognition: the user picks the preset.
- No accounts, no database, no use over the internet.

## Approaches

| Approach | Trade-off |
|----------|-----------|
| **A. Texture maps from the photo with OpenCV, on a displaced slab (chosen)** | Offline, fast, repeatable. Depth is a guess from brightness. |
| B. AI depth and material models | Better depth, but gigabytes of downloads and a slow CPU run. |
| C. Only put the photo on the current shape | Smallest change, but no bumps and no rough or shiny areas. |

The user accepted A and the flat slab.

## Behaviour

- A switch in the left column: **Material** (default) and **Object** (the present behaviour, unchanged).
- Material mode after upload: extract maps, show colours, show the slab. No extra click.
- Maps: base colour, height, normal, roughness. PNG, at most 1024 pixels on the long side.
- The slab keeps the photo's proportions, is a closed mesh, and its top surface has real relief.
- Ball and cube are previews. **Export writes the shape that is shown.**
- Sliders act at once in the viewport. Undo and redo cover them.
- Render, Save and Open work in Material mode too.

## Constraints

- Temporary files only in `Temporary Files/`. No commit unless the user asks.
- No new Python or JavaScript packages.
- The present API and all 82 tests keep working.
