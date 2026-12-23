# Installation - Image3D Studio

## Quick start on Windows

1. Install Python 3.11 or newer (see step 1 below).
2. Double-click `Start Image3D Studio.bat` in the project folder.

The first start needs the internet and can take a few minutes, because it installs the packages. After
that the browser opens by itself each time. Keep the black window open while you use the app, and close
it to stop the app. When the app is already running, the file only opens the page.

To start it from the desktop, right-click the file and choose **Send to > Desktop (create shortcut)**.
Do not move the file itself out of the project folder.

The steps below do the same by hand.

## 1. Python

Install Python 3.11 or newer from https://www.python.org/downloads/.
On Windows, choose **"Add python.exe to PATH"** in the installer.

Check the version:

```bash
python --version
```

## 2. Get the project

Put the project folder anywhere, for example `C:\Image3D-Studio`.

## 3. Create a virtual environment

Windows (PowerShell or Command Prompt):

```bat
cd C:\Image3D-Studio
python -m venv .venv
.venv\Scripts\activate
```

Linux or macOS:

```bash
cd Image3D-Studio
python3 -m venv .venv
source .venv/bin/activate
```

## 4. Install the dependencies

```bash
pip install -r requirements.txt
```

The requirements are small: FastAPI, Uvicorn, Pydantic, Pillow, NumPy,
OpenCV (headless), Trimesh, python-dotenv, Pytest and HTTPX.

AI packages are **not** installed automatically and the app does not use
them. They are large downloads that a future version may need:

| Package | Purpose | Size (approx.) |
| --- | --- | --- |
| PyTorch | Runs SAM 2 and Depth Anything | 200 MB - 2.5 GB (CPU / CUDA build) |
| SAM 2 | Object segmentation | 150 - 900 MB per checkpoint |
| Depth Anything | Monocular depth estimation | 100 - 1.3 GB per checkpoint |

The app uses no AI models and does not download anything. Material mode and
Object mode both use OpenCV, NumPy and Trimesh only.

## 5. Optional settings

Copy `.env.example` to `.env` and change values if needed. `run.py` reads the
`.env` file in the project folder when it starts. A variable that is already
set in your environment is not replaced by the file. Set
`IMAGE3D_STORAGE_DIR` to keep uploads and projects outside the source folder.
The app also works with no `.env` file.

## 6. Start the application

```bash
python run.py
```

Open http://127.0.0.1:8000 in your browser.

Use another port:

```bat
set IMAGE3D_PORT=8100
python run.py
```

Linux or macOS: `IMAGE3D_PORT=8100 python run.py`

## 7. Run the tests

```bash
pytest backend/tests -q --basetemp="Temporary Files/pytest"
```

The test run writes its temporary files to `Temporary Files/pytest`.

## 8. Folder created at startup

```text
storage/uploads          original uploaded images
storage/projects         saved projects (image, analysis, model, edits, maps)
storage/generated_models generated 3D files (Object mode)
storage/textures         material texture maps and their settings (Material mode)
storage/masks            segmentation masks
storage/depth_maps       depth maps
storage/renders          rendered PNG images
storage/exports          exported models and texture files
```

The original uploaded image is never changed. Each upload gets its own folder
in `storage/uploads`, for example:

```text
storage/uploads/6f1c.../original.png
storage/uploads/6f1c.../metadata.json
storage/uploads/6f1c.../analysis.json
storage/masks/6f1c.../c01.png
storage/masks/6f1c.../overlay.png
storage/generated_models/<model id>/model.json
storage/generated_models/<model id>/parts/p01.npz
storage/projects/<project id>/project.json
storage/projects/<project id>/image.png
storage/renders/<render id>/render.png
storage/exports/<export id>/model.glb   (also .gltf, .obj, .mtl, .stl)
storage/textures/<upload id>/basecolor.png   (also height, normal, roughness)
```

**Material mode** (the default) starts after an upload. It makes four PNG
maps and a colour list from the photo, stored in `storage/textures/<id>/`. The
viewport shows the surface with those maps. **Render** and **Export** use the
same settings: the export folder holds GLB, GLTF, OBJ, MTL, STL, the maps and
a ZIP file with all of them. OBJ needs its MTL file and the PNG maps, so use
the ZIP download for it. STL has no texture.

**Object mode** runs the analysis automatically after an upload, and the 3D
model follows it. Both use OpenCV, NumPy and Trimesh only. They need no AI
model and no internet connection. The analysis works on a copy with at most
768 pixels on the long side. A model of two parts has about 50,000 triangles
by default.

Click **Render** to draw the model with its material values and save a PNG in
`storage/renders/`. The render is made on the CPU and needs no GPU.

Click **Export** to write the model to GLB, GLTF, OBJ and STL files in
`storage/exports/`. The dialog lists each file and its download link. The
export uses the same material values as the viewport. STL has no colours.

Selection and material edits stay in the browser until you click **Save**.
The project then keeps the image, the analysis, the model, the material
edits, the selected part and the undo history in `storage/projects/<id>/`.
**Open** reads a saved project back into the editor. A material project keeps
its image, maps and settings, but not its undo history.

The size limit is 25 MB. Change it with `IMAGE3D_MAX_UPLOAD_MB`.

## Troubleshooting

**Port already in use.** Set `IMAGE3D_PORT` to another number.

**"Backend offline" in the app.** The server is not running. Start
`python run.py` and reload the page.

**Blank viewport.** The browser needs WebGL 2. Update the graphics driver, or
try Chrome or Edge. The page shows an error message when WebGL fails.
