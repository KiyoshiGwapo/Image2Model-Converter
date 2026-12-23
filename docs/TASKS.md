# TASKS

`- [ ]` is open, `- [x]` is done or closed. A task is closed only when the user says so.

## Backlog

- [ ] **Small known limits of Material mode** (not planned, found in the reviews of 2026-12-23):
  - The back of the slab shows the photo mirrored.
  - Very thin grout lines may be missing in the real relief (the grid has about 129 points on the long
    side). The light effect still shows them.
  - Some programs ignore the roughness slider in the OBJ file. GLB keeps it.
  - A render of 4 megapixels through the API needs about 2.3 GB of memory. The screen uses 1600 x 1200.
  - A crash during a save can leave a `.tmp` folder in `storage/projects/`.
- [ ] **Old files in `storage/` are never deleted.** Decide if the app needs a cleanup function.

## In progress

- [ ] **One-click start on Windows (built 2026-12-23).** `Start Image3D Studio.bat` sets the app up the
  first time, starts it and opens the browser. The assistant ran it in a clean copy without `.venv`, a
  second time while the app was running, and with a busy port. It used a stand-in for the browser and
  did not test a computer without Python.
  **To do by the user:** double-click the file and check that the app opens in your browser.

- [ ] **Material mode: stone, wood and tile (built 2026-12-23).** Colours, texture maps, slab with
  relief, ball and cube, presets and sliders, render, export and projects. 231 backend tests pass. The
  assistant checked the screen in a browser with computer-made pictures, not with real photos. It did
  not open the exported files in Blender or another 3D program.
  **To do by the user:**
  1. Double-click `Start Image3D Studio.bat`.
  2. Upload a real photo of stone, of wood and of tile.
  3. Try the presets and sliders. For white grout, tick **Invert bumps**.
  4. Export, and open the GLB file in the 3D program that you use.
  5. Say if the result is good, or what looks wrong.

## Done

- [x] Phases 1 to 8: upload, analysis, object model, part editing, projects, render and export
  (2026-12-13).
