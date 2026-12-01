# A picture redrawn as a slide keeps a slide size the user names (shipped)

Why: the step that gives a redrawn picture its own page size made an exception only for 16:9
and for an existing deck. A user who names another size (OfficeVal 046: two 30×20 cm slides)
would get the picture's size instead, and the mapping that follows was written for 1280 × 720
only.

## Shipped
- The pptx-pages skill's "Redrawing a picture as an editable slide" step 1: any slide size or
  shape the user names keeps the picture off its own size, and the mapping onto a set size is
  written for a canvas of W × H, with a size in cm turned into px at 96 to the inch
  (30 × 20 cm is 1134 × 756).

## Checked
- Live, DeepSeek Flash: 046 0.80 (before 0.61), a deck of two 30.0 × 20.0 cm slides.
- The step's picture-size rule on tasks that name no size: 053 0.52 and 0.45 (before 0.29), 055
  0.41 and 0.40 (before 0.26).
