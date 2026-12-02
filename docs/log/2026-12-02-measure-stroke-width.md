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
- Boxes and ellipses a picture repeats (three or more of one size and fill) are listed in the
  style most of them share: median fill, border colour, border width and corner, and the
  median size for a copy within 4% of it (`picture_alike.py`). In 055 one of the five step boxes read #7EB3D9 at 1 px where the others
  read about #8BBAD9 at 2 px; the agent copied it and the box failed the colour check. One of
  the five circles read 120 by 108 px against 116, and drawn that wide it no longer counted as a
  circle.
- A dashed box one line of text tall is found: its ends need only two dashes between the
  rounded corners when a pair of long dashed rows bounds it. 053's three dashed callout boxes
  were not listed at all, and the agent drew them with a white fill where the task checks none.
- A line of text whose middle is the middle of the box around it is listed as centred in its
  box (`picture_align.py`). The agent set 055's centred step descriptions left-aligned at the
  left edge it was given, and the check for centred text failed.

## Not verified

- Whether a live Flash run of 053 passes the curve and legend checks: the agent still picks the
  colour and the curve's shape.
