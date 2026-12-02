# measure_picture lists dashed boxes with their pale fill (shipped)

Why: a diagram often groups its steps in dashed frames with a faint tint inside (OfficeVal
051 has six). Each dash is a mark of its own, so measure_picture listed every side of a frame
as a line of 2 pt "text" and did not list the frame at all. The agent drew the frames by eye,
unfilled, and the checks on their size and fill failed.

## Shipped

- A row of dashes above a matching row below it, with a column of dashes down at least one
  side, is listed under "Dashed boxes" with its box, border colour and width, and the fill just
  inside it (or none where that is the background's). A side broken by an arrow or a label is
  joined back. Its dashes leave the text listing.
- A frame's tint that was also found as a plain box is listed once, as the dashed box, with that
  box's corner radius.
- The pptx-pages skill says a listed dashed box is one `<rect>` with that dash and fill.
- On the dev pictures: 051 lists its six coloured frames (not its grey legend, whose dashes are
  too faint) and 046 its three dashed boxes; the others list none.

## Not verified

- Dashes longer than 18 working pixels or thicker than 5 are not looked for.
