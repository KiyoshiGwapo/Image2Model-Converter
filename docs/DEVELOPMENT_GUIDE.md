# Development guide

Read [RULES.md](RULES.md) first. Temporary files go in `Temporary Files/` only.

## Daily routine

```bat
.venv\Scripts\activate
python run.py
python -m pytest backend/tests -q --basetemp="Temporary Files/pytest"
```

- Open http://127.0.0.1:8000. Reload the page after a change in `frontend/`; there is no build step.
- Restart the server after a change in `backend/`, or set `IMAGE3D_RELOAD=1` in `.env`.
- To try things without touching your own data, set `IMAGE3D_STORAGE_DIR` to a folder in
  `Temporary Files/` before you start the app.

## Add a page or panel

The app has one page. Add a panel or a dialog instead:

1. Add the HTML to `frontend/index.html`, with `.panel` or `.dialog` and ids in kebab-case. Give a panel
   `data-mode="material"` or `data-mode="object"` when it belongs to one mode.
2. Style it in `css/components.css` with the variables of `css/main.css`. When a class sets `display`,
   add a `[hidden]` rule, or the element stays visible.

## Add a component

1. Make `frontend/js/<name>.js` with an `el` object for its elements and one `setup<Name>()` function.
2. Create it in `js/app.js` and connect it with callbacks. Do not import one feature from another.

## Call the backend

- Use `fetch('/api/...')` with a relative address.
- Check `response.ok`. Show `detail` only when it is a string.
- Keep a request number, and drop an answer that is not the newest.

## Add an endpoint

1. Write the test in `backend/tests/`, with the `storage` fixture.
2. Put the logic in `backend/modules/<feature>/`. Raise the module's own exceptions.
3. Add the route in `backend/api/`, and register a new router in `backend/main.py` before the frontend
   is mounted.
4. Check every id with a pattern before you build a path.
5. Update the endpoint table in ARCHITECTURE.md and the README.

## Add a material preset or setting

1. Change `backend/modules/material_maker/settings.py`. The browser gets the presets from the API.
2. A new preset also needs a button in `index.html`. A new setting needs a control in `material.js`, and
   must have the same effect in the preview (`three/surface.js`), the render (`renderer/surface.py`)
   and the export (`exporter/surface.py`).
3. Old projects must still open: give a new setting a default value.

## Add a database table

There is no database. For a new kind of data, add a folder name to `STORAGE_SUBDIRS` in
`backend/config.py`, a `.gitkeep` and a `.gitignore` line, and describe it in DATABASE_SETUP.md.

## Add an app setting

1. Read it in `backend/config.py` with a safe default. Name it `IMAGE3D_...`.
2. Add the name to `.env.example`, without a real value for a secret.
3. Describe it in INSTALLATION.md.

## Tests

- One area: `python -m pytest backend/tests/test_material.py -q --basetemp="Temporary Files/pytest"`.
- To run groups at the same time, give each one its own `--basetemp` folder.
- `test_surface.py` is the slowest file, because it renders and exports.
- The frontend has no automated tests. Check it in a browser (ask the user before you use a browser MCP): upload, both modes, sliders, undo, render,
  export, save, open, and the console.

## Troubleshooting

| Problem | Do this |
|---------|---------|
| The `.bat` file fails during setup | Check the internet connection; if it fails again, delete `.venv` and start it once more |
| Port already in use | Set `IMAGE3D_PORT` in `.env` to another number |
| "Backend offline" in the app | Start `python run.py` and reload the page |
| `No module named ...` | Activate `.venv`, then `pip install -r requirements.txt` |
| Blank viewport | The browser needs WebGL 2; update the graphics driver or try Chrome or Edge |
| White lines stand out of the surface | Tick **Invert bumps** |
| OBJ opens without texture | Download the ZIP, unpack it, and open the OBJ from that folder |
| "The project folder is in use" | Close the programs that use files of that project and save again |
| An element with `hidden` still shows | Its class sets `display`; add a `[hidden]` rule |
