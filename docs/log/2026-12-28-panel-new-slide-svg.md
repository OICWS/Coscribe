# Save a new slide as SVG in a generated deck (shipped)

Adding a slide in the panel used to introduce an HTML source into a generated
deck. Following edits could turn the other pages into HTML too (#2083).

## Shipped

- Write the fixed New slide layouts in page units. Keep real PowerPoint text
  boxes, list markers and tables. Show the same wrapping and bullets in the
  slide picture and thumbnail.
- Compare the new drawing and its dependencies to the submitted section
  before accepting the SVG. Keep the existing path for templates, automatic
  layout and sections that cannot be represented exactly.
- Check the slide order, comments and exact undo. Test another title edit,
  a rebuild and a changed heading at publication.

[Before](screenshots/2083-new-slide-before.png) and
[after](screenshots/2083-new-slide-after.png) show the Bullets layout in
the same quarterly review.

## Not verified

- Office on Windows with a saved copy of each layout.
