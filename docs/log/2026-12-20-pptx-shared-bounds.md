# Shared slide position and size edits (partly shipped)

## Shipped

The app and the PowerPoint copy editor share coordinate conversion, field
selection and mutation. The app accepts slide inches and retains group paths.
Local copy clients use integer EMUs and the inspected revision and IDs.
Only top-level shapes with explicit, unlocked frames offer the new action.
The Slides card keeps its existing capabilities. HTTP stays read-only.

Tests move a shape to zero and resize one axis. They reopen both outputs,
check the untouched coordinates and compare receipts. An injected one-EMU
change to a namesake prevents publication. The CLI test edits a label, a
cell and a frame in one batch.

## Not verified

Desktop PowerPoint rendering and the final Windows build.

## Follow-ups

Sync after the table cell prerequisite merges. Picture replacement is separate.
