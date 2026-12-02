# measure_picture reads a drawn line at the width it was drawn (shipped)

Why: measure_picture counted the ink pixels across a line. A renderer's soft edge counted as
ink, and across a slanted curve a column of pixels is longer than the line is wide, so lines read
one to three pixels too wide. In OfficeVal 053 the agent drew the three cables and the legend
lines at 3.4 pt where the task checks 1.5 to 3 pt (and 1.5 to 2.5 pt for the legend).

## Shipped

- Each thin stroke's width is now the share of ink in each pixel across it, summed and turned
  to the line's slant, the median along its middle (`picture_strokes.py`). 053's cables read
  3.2, 2.9 and 3.0 page px (2.2 to 2.4 pt) instead of 4.5 and 3.8; a thick slanted bar whose
  inside the old count missed reads at its full width.
- Box borders and dashed outlines are measured as before.

## Not verified

- Whether a live Flash run of 053 passes the curve and legend checks: the agent still picks the
  colour and the curve's shape.
