# Move or resize an object without rebuilding the deck (shipped)

## Why

Dragging one object in the Slides card turned its page from SVG into a
section and built the whole deck again. The receipt then said that the
look of the slide was not verified, and the next build started from
another source than the one the page was written in (#1786).

## Shipped

- A shape, a line, a picture or a text moves in the page's own source,
  also as a member of a card. Shapes, lines and pictures can be resized.
  Several objects dragged together are one edit.
- Only that slide's XML is written. Every other part of the file keeps
  its bytes, and the source, the file, the manifest and undo commit
  together, as for a title.
- Three proofs come before the write. The page converted again shows
  what was asked for and nothing else. The page built as it is gives the
  saved slide, which also finds the shape. The edited build differs from
  the saved slide only in the frame, by the distance that was asked for.
- Pages with charts, notes, gradients, shadows, arrows, icons and groups
  are covered. A local title save works on such decks too.

A full build still makes every other change: a chart, a table or a
drawing, a text box's width, a page on a template, and any page of a
deck that has a page saved as a section.

## Not verified

The saved slides in PowerPoint on Windows.

## Follow-ups

- Moving a chart, a table or a drawing in the page's own source. One such
  move turns its page into a section, and then the whole deck uses full
  builds.
