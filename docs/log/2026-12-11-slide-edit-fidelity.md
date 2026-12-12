# Preserve the last good Slides revision (partly shipped)

The panel switches from a page preview to individual elements during editing. A group
containing an icon could lose its drawing at that step. Text near the edge of a 1920 × 1080
page could land outside the editor.

## Shipped
- The SVG converter expands icons when measuring bounds, keeps the icon source and
  carries inherited paint into editable shapes. Text uses the source viewBox for both
  coordinates and type sizes.
- Panel edits, slide arrangement and undo/redo build in a private directory. The panel
  checks every slide for compiler and schema errors before publication. Layout advice
  still reaches the editor. Assets stay in place and the candidate uses their original paths.
- If the PPTX cannot be replaced, the panel rolls back changed pages, the manifest,
  comments and undo state. Template builds now record their dependence on a template.
  The panel refuses template rebuilds and incompatible mixed canvases.
- Undo and redo check the snapshot digest and refuse to overwrite unbuilt page changes.

## Not verified
- Windows PowerPoint rendering and real file locks. Tests inject a sharing failure.
- Recovery after a process kill or power loss in the middle of publishing several files.

## Follow-ups
- #1359 tracks native template editing, mixed canvas support and asset retention.
