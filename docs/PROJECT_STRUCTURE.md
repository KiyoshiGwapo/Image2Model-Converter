# Project structure

```text
Image2Model-Converter/
  CLAUDE.md                      rules and guide for AI agents
  README.md                      features, API and limits
  requirements.txt               Python packages
  run.py                         loads .env and starts the server
  Start Image3D Studio.bat       one-click start for Windows: setup, start, browser
  .gitattributes                 keeps Windows line ends in .bat files
  .env.example                   names of the settings
  Temporary Files/               the only place for temporary files (not in git)
  backend/
    main.py                      builds the FastAPI app
    config.py                    paths and settings
    api/
      health_routes.py           status and computer facts
      upload_routes.py           image upload
      material_routes.py         texture maps and colours
      surface_routes.py          surface mesh, render and export (Material mode)
      analysis_routes.py         analysis, overlay, masks
      model_routes.py            model build and mesh data
      project_routes.py          save, list, open
      render_routes.py           model render, saved renders; also defines RenderMaterial
      export_routes.py           model export, downloads
    modules/
      image_upload/
        validator.py             checks extension, content and size
        service.py               saves and reads uploads
      material_maker/
        settings.py              surface settings, limits and presets
        maps.py                  photo to colours and texture maps
        geometry.py              slab, sphere and cube with UVs
        service.py               cache and files
      image_analysis/
        preprocess.py            decodes, rotates by EXIF, makes smaller
        segmentation.py          foreground and components
        analysis.py              full analysis, quality, overlay
        service.py               cache and files
      model_builder/
        builder.py               mask to closed mesh
        service.py               saves and reads models
      project_manager/
        service.py               object projects, list, safe folder swap
        material.py              material projects
      renderer/
        rasterizer.py            CPU z-buffer renderer
        service.py               object renders, saved renders
        surface.py               textured material renders
      exporter/
        service.py               object exports, saved exports
        surface.py               textured material exports and ZIP
    utils/
      file_manager.py            storage folders, safe names, ids
      hardware.py                CPU, RAM, disk, PyTorch found or not
      logger.py                  logging setup
    tests/                       pytest files, one for each area
  frontend/
    index.html                   the single page, with all dialogs
    css/
      main.css                   design tokens and base styles
      layout.css                 top bar, columns, status bar
      viewport.css               3D view
      components.css             buttons, panels, lists, dialogs
    js/
      app.js                     entry point, modes, connects the modules
      upload.js                  drop zone, preview, metadata
      material.js                Material mode: maps, colours, settings, history
      analysis.js                components list and overlay
      model.js                   build and load the object model
      editor.js                  part selection, materials, undo and redo
      project.js                 new, save, open
      render.js                  render dialog
      export.js                  export dialog
      viewport.js                3D view: render loop, picking, model and surface
      three/                     camera, controls, model, renderer, scene, surface
    vendor/three/                Three.js r160 and OrbitControls
  storage/                       user data, one folder per kind (not in git)
  ai_models/                     empty folders for optional AI weights
  docs/                          project docs
    superpowers/                 specs and plans of past work
```

## Layers, with one example

The user clicks **Export** in Material mode:

1. Screen: `js/export.js` asks `app.js` for the request. It gets the address and the settings from
   `material.js`.
2. Request: `POST /api/uploads/{id}/surface/export` with the settings as JSON.
3. Route: `api/surface_routes.py` checks the settings. A value out of range gives 422.
4. Service: `modules/exporter/surface.py` loads the maps through `material_maker/service.py` and builds
   the mesh with `material_maker/geometry.py`.
5. Disk: the files, `model.zip` and `export.json` go to `storage/exports/<new id>/`.
6. Answer: 201 with the file list. The dialog shows the sizes and the **Download** links.

If a step fails, the new folder is removed, the route answers with an error, and the dialog shows the
message.
