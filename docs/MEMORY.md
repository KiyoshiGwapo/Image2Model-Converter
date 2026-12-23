# MEMORY

Search this file by topic or date. Update it at the end of each session.

## Context

Image3D Studio is a local app for one user. It turns a photo into a 3D form. The main use since
2026-12-23 is materials: stone, wood and tile.

## Decisions

- 2026-12-23: **The git history was made into one commit, without AI co-authors** (user's request). The
  first commit listed Copilot as co-author. The old commits are kept only on the user's computer, under
  the git ref `refs/backup/before-one-commit`. To look at them: `git log refs/backup/before-one-commit`.
- 2026-12-23: **Agents ask before they use an MCP** (user's rule). See RULES.md, rule 10. The Playwright
  MCP that was used for the browser checks is not part of this project. Its installed files were
  compared with the official npm release 0.0.86 and are identical.
- 2026-12-23: **One-click start with a `.bat` file** (user's request). `Start Image3D Studio.bat` makes
  `.venv` when it is missing, installs packages only when `requirements.txt` changed, and runs
  `run.py --open`. That option opens the browser only after the server answers, and opens the running
  app instead of starting a second one. The file needs CRLF line ends (`.gitattributes`).
- 2026-12-23: **This is the user's own project** (user: "its my own project so delete these"). The open
  questions about purpose, next goals and success criteria were removed from PRD, TASKS and DESIGN. Do
  not ask them again.
- 2026-12-23: **Temporary files go only in `Temporary Files/` in the project** (user's rule). See
  RULES.md, rule 1. The test command has `--basetemp` for this reason.
- 2026-12-23: **Material mode is the main use and the default; Object mode stays** (user's goal: stone,
  wood and tile). A photo that fills the frame became one plain block in Object mode.
- 2026-12-23: **Maps are made with OpenCV, without AI** (approved by the user with the design). Works
  offline and gives the same result each time, but the depth is an estimate. The other ways are in
  `docs/superpowers/specs/2026-12-23-material-mode-design.md`.
- 2026-12-23: **The 3D result is a flat slab; ball and cube are previews** (approved by the user).
- 2026-12-23: **"Invert bumps" was added** (assistant's choice). Bright areas are high, so white grout
  would stand out. To remove it: the checkbox in `index.html` and the `invert` setting.
- 2026-12-23: **The texture repeat is mirrored and stored in the UVs** (assistant's choice). No visible
  seams, and no special texture settings in other programs.
- 2026-12-23: **A new photo or a project of the other kind is a new project** (found in review). Before,
  Save replaced the last project without a question. The code is `detach()` and `save()` in
  `frontend/js/project.js`.
- 2026-12-23: **`run.py` loads `.env`**. It was documented before, but no code did it.
- 2026-12-23: **16-bit greyscale photos are scaled to 8 bit** in `image_analysis/preprocess.py`. They
  became almost white before. This works for both modes.
- 2026-12-23: **No database**. `DATABASE_SETUP.md` describes the file storage instead (user's choice).

## Glossary

| Word | Meaning |
|------|---------|
| Base colour map | the photo as a texture |
| Height map | grey picture; bright is high |
| Normal map | direction of the surface at each point; makes small bumps visible in the light |
| Roughness map | rough or shiny at each point |
| Metalness | how much the surface looks like metal |
| Bump | strength of the relief |
| Slab | the flat plate with the photo's proportions |
| Component | one shape that Object mode finds in the photo (`c01`) |
| Part | the 3D mesh of one component (`p01`) |
| UV | the place on the texture for each point of the mesh |

## Session log

- **2026-12-23**: Checked the code for malicious parts and found none (SECURITY.md). Built Material mode
  with Sonnet and Haiku agents, with a review of each part. 231 tests pass (82 before). Checked in a
  browser with computer-made pictures. Created `CLAUDE.md` and this docs set. Then added the one-click
  start file.
- **2026-12-13**: Phases 1 to 8 of the app.
