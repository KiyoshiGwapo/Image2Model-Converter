# CLAUDE.md - Image3D Studio

Rules and guide for every AI agent that works in this repository.
Full rules: [docs/RULES.md](docs/RULES.md). They come before everything else.

## Rules in short

1. **Temporary files go in `Temporary Files/` inside this project, and nowhere else.**
   Never use the system temp folder, `/tmp`, an agent scratchpad or any other folder outside the
   project. This covers scripts, test output, screenshots, logs, downloads and test environments.
   Delete your own temporary files when the work is done.
2. Anything else outside the project folder needs the user's permission first: say what, which path
   and why.
3. Never read `.env`. Use the names in `.env.example` only.
4. Do not commit or push unless the user asks. No AI attribution lines in commits.
   Never list Copilot or another AI as co-author; check the commit messages before every push.
5. Tests first for new behaviour. Finish with the full suite green.
6. Update the docs in the same change (table below).
7. Files in `storage/` are the user's data. Do not change or delete them without permission.
8. Ask the user before you use any MCP (also Playwright): say which one, what for and what it touches.

## Project

Image3D Studio turns one photo into a 3D form in the browser. It is a local app for one user, with no
login, no database and no AI model.

- **Material mode** (default): a photo of stone, wood or tile becomes a textured slab, ball or cube.
- **Object mode**: a photo of an object becomes a solid model with parts.

| Part | Technology |
|------|------------|
| Backend | Python 3.11+, FastAPI, Uvicorn, Pydantic |
| Image and mesh work | Pillow, NumPy, OpenCV (headless), Trimesh |
| Frontend | HTML, CSS, JavaScript modules, no build step |
| 3D view | Three.js r160, vendored in `frontend/vendor/three/` |
| Data | Plain files in `storage/` |

## Layout

```text
backend/api/        HTTP routes: check input, turn errors into status codes
backend/modules/    features: upload, analysis, model, material, projects, render, export
backend/utils/      storage folders, logging, hardware facts
backend/tests/      pytest suite
frontend/           index.html, css/, js/, vendor/
storage/            user data (not in git)
docs/               project docs
Temporary Files/    the only place for temporary files (not in git)
run.py              start script
Start Image3D Studio.bat   one-click start for Windows
```

## Commands

| Task | Command (from the project folder) |
|------|-----------------------------------|
| Create environment | `python -m venv .venv` |
| Activate (Windows) | `.venv\Scripts\activate` |
| Install | `pip install -r requirements.txt` |
| Start | `python run.py`, then open http://127.0.0.1:8000 (`--open` opens the browser) |
| Start with one click (Windows) | double-click `Start Image3D Studio.bat` |
| Test | `python -m pytest backend/tests -q --basetemp="Temporary Files/pytest"` |

Keep `--basetemp`: without it pytest writes to the system temp folder. Pytest empties the folder named
there at every run, so never point it at a folder with other files.

For a manual test, set `IMAGE3D_STORAGE_DIR` to a folder in `Temporary Files/`, so that the user's
`storage/` stays clean.

## Docs

| Read | For |
|------|-----|
| [docs/RULES.md](docs/RULES.md) | permanent working rules |
| [docs/TASKS.md](docs/TASKS.md) | what is open, what the user must do |
| [docs/PRD.md](docs/PRD.md) | what is built, goals, non-goals |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | layers, modules, endpoints |
| [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md) | file map |
| [docs/MEMORY.md](docs/MEMORY.md) | decisions and session log (search it, do not read it whole) |
| [docs/DESIGN.md](docs/DESIGN.md) | screens and UI conventions, before UI work |
| [docs/DATABASE_SETUP.md](docs/DATABASE_SETUP.md) | file storage (there is no database) |
| [docs/SECURITY.md](docs/SECURITY.md) | access, input checks, secrets |
| [docs/DEVELOPMENT_GUIDE.md](docs/DEVELOPMENT_GUIDE.md) | how to add things, troubleshooting |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | installation for the user |

After every change update TASKS and MEMORY, plus each doc that the change touches.
