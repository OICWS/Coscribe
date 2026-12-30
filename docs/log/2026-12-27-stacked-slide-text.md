# Keep generated pages editable when a text spans several SVG lines (shipped)

Why: the probes used to find the edited object gave a continuation line an
ID. That split one visible paragraph into two text boxes and made unrelated
edits on the same slide fall back to HTML (#2083).

## Shipped

- The panel joins lines using the compiler's own rule before assigning
  temporary IDs. Named elements and card groups retain their boundaries.
- A successful save writes a single SVG source. The re-conversion, native
  slide comparison and package checks still decide which edits qualify.
- Tests exercise the recorded Q3 cover, including words in a continuation,
  colour, movement, unchanged slides, rebuild and byte-for-byte undo.

## Not verified

- Office: check the joined text and grouped cards in desktop PowerPoint on Windows.

## Follow-ups

- #2083 tracks other edit types and mixed source folders separately.
