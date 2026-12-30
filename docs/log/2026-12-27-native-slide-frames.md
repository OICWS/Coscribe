# Move and resize native PowerPoint objects (shipped)

A presentation saved in PowerPoint can contain drawings a page source cannot reproduce.
The native writer needs to position those objects without flattening the drawing.

## Shipped

- The standalone PPTX engine identifies top-level shapes, pictures, groups, tables and
  charts with explicit positions. It can move their frames. Resize also works on those
  objects except tables, whose rows and columns have separate sizes.
- The writer binds both coordinates to the inspected revision. It checks shape locks,
  preserves aspect locks and keeps a group's child coordinates intact. The receipt
  names the changed edges. The CLI accepts the same two operations.
- Six tests failed before the fix. The new tests cover group identity after reordering,
  invalid dimensions, lock combinations, a tampered write and byte-exact undo and redo.

## Not verified

- Office on Windows. Open the edited files without repair and drag the group as a unit
  in PowerPoint in the [Office run](https://github.com/OICWS/Coscribe/issues/2024).

## Follow-ups

- [#2083](https://github.com/OICWS/Coscribe/issues/2083) tracks the panel controls, native
  text formatting and editing a generated slide saved outside Coscribe.
