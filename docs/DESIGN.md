# DESIGN

## App conventions

The app is one page with a dark theme.

| Area | Material mode | Object mode |
|------|---------------|-------------|
| Top bar | name, project, New, Open, Save, Undo, Redo, Render, Export, backend status | the same |
| Left column | mode switch, Source Image, Colours, Texture maps | mode switch, Source Image, 3D Model, Components |
| Centre | 3D viewport with camera buttons | the same |
| Right column | Material: preset, shape, sliders, Invert bumps, Reset | Properties of the selected part |
| Status bar | last message, triangle count, computer facts | the same |

- Material is the default mode. A mode change keeps the photo and makes the other result when needed.
- An upload starts everything by itself. The user does not need to click.
- Rough, Metal and the light effect of Bump change while the slider moves. The slab's real relief and
  Repeat change when the slider is released.
- A preset sets all sliders and keeps the shape. **Reset material** goes back to the preset.
- Each mode has its own undo history. One slider drag is one step.
- **Render** and **Export** use what is on the screen, and open a dialog with the result.
- **Save** asks for a name the first time. A new photo, or a project of the other kind, is a new
  project, so Save asks again and never overwrites the last one.
- **New** and **Open** do not warn about unsaved edits.
- The camera view and the undo history of a material are not saved.

## Conventions

- **Colours, radius and font:** use the CSS variables in `css/main.css` (`--bg-panel`, `--accent`,
  `--danger`, `--ok`, ...). Add a variable before you repeat a new colour.
- **Buttons:** `.btn`; add `.btn-primary` for the one main action and `.btn-small` inside panels.
  A group of choices uses real buttons with `aria-pressed`.
- **Panels:** `.panel` with `.panel-header` and `.panel-body`. `data-mode` says which mode shows it.
- **Facts:** a `<dl class="meta-grid">` with name and value pairs. There are no data tables.
- **Lists:** `<ul>` with a button in each row, and a thumbnail when there is an image.
- **Dialogs:** the native `<dialog>` with `.dialog`; add `.dialog-wide` for images and file lists.
- **Names:** ids and classes in kebab-case; JavaScript functions in camelCase.
- **Text from data:** use `textContent` and DOM elements, never `innerHTML`.
- **Width:** columns get narrower below 1180 px. There is no phone layout.

## Look of the preview

The values are at the top of `js/three/surface.js`. A rough surface must look like the photo: on
2026-12-23 the stone and wood test photos were within 4 % of the photo's average colour in the Front
view. A smooth surface shows reflections, so glossy tile looks paler. Check both when you change a
light. Object mode uses the same scene lights, so do not change those for materials.

## UX

- **Feedback:** every action writes a short message to the status bar.
- **Errors:** shown next to the place where they happened, with `role="alert"`, and in the status bar.
  Show the server's `detail` only when it is text; a 422 answer has a list.
- **Empty states:** say what is missing and what to do next.
- **Honest limits:** the Material panel says that bumps are estimated from light and dark areas. The 3D
  Model panel says that hidden sides are not real.
- **Keyboard:** the drop zone works with Enter and Space. Focus has a visible outline. There are no
  shortcuts for undo and redo.

## Ideas not built

- Better depth from an AI model. Not built; it needs a large download.
