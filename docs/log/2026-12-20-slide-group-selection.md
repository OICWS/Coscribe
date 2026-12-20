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

## Not verified

- No live controls are connected yet. Browser input and visual acceptance
  belong to the editor integration.

## Follow-ups

- #1542 tracks the editor integration after #1715 and #1719. Refresh the tree
  after each save, show the exact target and keep grouped edits out of the
  whole-section write path.
