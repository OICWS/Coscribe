# A drawn star or flat-topped hexagon in a built deck is PowerPoint's own shape (shipped)

Why: a page's five-pointed star or hexagon, written as a `<polygon>` of its corners, came out as
a freeform. It looks right, but PowerPoint (and anything that reads the deck) sees a custom
shape, resizing it means editing points, and OfficeVal's picture checks count only `star5` and
`hexagon`: in 072 the closing page's stars counted as none.

## Shipped
- `tools/office/pptx/engine/presets.py`: a ten-corner polygon that is an upright five-pointed
  star becomes `star5`, its inner radius as `adj` (PowerPoint's default stretches draw a regular
  star in any box); a six-corner polygon with a flat top and bottom becomes `hexagon`, its corner
  inset as `adj`. A hexagon with a point up stays a freeform.
- The pptx-pages skill names the two shapes beside the diamond, triangle and box.

## Checked
- `tests/test_deck_engine_tool.py`: a regular star becomes `star5` with adj about 19098 (the
  default), a flat hexagon `hexagon` with its inset, a pointed-up one stays a freeform.
- Rendered in LibreOffice with the freeform outline drawn over each: the outlines coincide.
- Polygons in every earlier dev run's pages: 153 stars and 28 flat hexagons become presets; one
  ten-corner polygon (not a star) stays a freeform.
- 072's pages from the last Flash run rebuilt and regraded: −19 → −16. 051, 052, 055, 056 and
  057 rebuilt: unchanged.
