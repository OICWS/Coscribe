# A diamond, triangle or box drawn as a polygon becomes that PowerPoint shape (shipped)

Why: in dev task 056, a flowchart redrawn from a picture, the two decision diamonds were drawn as
`<polygon>` elements and came out as freeforms. PowerPoint, and the task's checks, saw no
diamond, so both decision steps went missing, and with them every check on the rows, arrows
and branches. In dev task 053 the user asked to keep the picture's proportions. The agent
added margins of its own, so every element sat off its spot.

## Shipped
- The deck engine (`tools/office/pptx/engine/presets.py`): a page's `<polygon>` whose corners
  trace a diamond, an upright triangle or an upright rectangle, within a pixel, is built as that
  preset (`diamond`, `triangle`, `rect`). Any other polygon, and any transformed polygon, stays a
  freeform. The page source is unchanged.
- The PPTX Pages skill, under redrawing a picture:
  - A request to keep the proportions scales both axes by the smaller scale and centres the
    picture, adding no margin of its own.
  - Those polygons become native shapes.
- One run each on `deepseek-flash`, against the full dev pass:

  | Dev task | Before | After |
  |---|---|---|
  | 051 | 0.18 | 0.38 |
  | 052 | 0.38 | 0.47 |
  | 053 | 0.13 | 0.36 |
  | 056 | 0.26 | 0.45 |
  | 055 | 0.44 | 0.24, then 0.38 |

  The five runs cost $0.33 in all.

## Not verified
- The shapes in the real PowerPoint on Windows. The test checks their geometry and frames, and
  LibreOffice renders them.

## Follow-ups
- The redraw tasks still lose most points on exact sizes, colours and icons (055, 053). A tool
  that measures the picture's boxes, lines and colours would give the agent numbers instead of
  estimates.
