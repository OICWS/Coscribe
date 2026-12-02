# A drawn ring slice, pie wedge, chord or arc becomes a PowerPoint shape (shipped)

Why: a picture redrawn as slides often has a ring cut into coloured slices (OfficeVal 072's
four-part ring). The agent draws each slice as an SVG path of arcs, and the build turned it into
a freeform. PowerPoint does not show that as a ring slice, and the slice can't be edited as one.

## Shipped

- A path made of one circular arc and lines becomes a native preset with its angles: a ring's
  slice a block arc (with its band's thickness), a wedge from the centre a pie, an arc closed
  by its chord a chord, and an unfilled open arc an arc. An elliptical arc, a transformed path
  and any other outline stay freeforms.
- The pptx-pages skill says to draw each slice of a segmented ring as its own path.
- Re-grading the last Flash run's pages for 072 with the new build: 8 to 13 of 86. Nothing else
  changes for 046, 051, 052, 055, 056 or 057.

## Not verified

- How the shapes look in PowerPoint on Windows: checked in LibreOffice renders only.
