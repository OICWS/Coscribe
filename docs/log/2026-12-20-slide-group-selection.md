# Navigate the inspected slide groups in the web client (partly shipped)

A single rendered drawing can contain multiple selectable building symbols. The
object the user picked has to survive zoom, nested transforms and stale reads.

## Shipped

- Callers of getSlideParts can opt into the existing selection contract by
  passing the editor canvas size. Ordinary panel reads incur no extra request.
- Pointer and keyboard navigation share the inspected nodes. Hit testing uses
  canvas coordinates and drawing membership. Text remains separately editable.
- The icon request binds the page version, source revision and selected key.
  Movement is converted to the containing group's local coordinate system.

- SlideGroupTarget uses the existing floating toolbar, layer menu, colour
  picker and confirmation dialog. The frame is scoped to a revision and key.
  Use pointerDown for the initiating hit to prevent browser focus loss.
  A miss stays with the ordinary editor.

![Isolated target component with the right building selected](screenshots/grouped-icon-target.png)

## Not verified

- No live controls are connected yet. Browser input and visual acceptance
  in the full editor belong to the integration. The isolated Chromium check
  used a real projection with a recording write callback.

## Follow-ups

- #1542 tracks the editor integration after #1719. Refresh the tree
  after each save, show the exact target and keep grouped edits out of the
  whole-section write path.
