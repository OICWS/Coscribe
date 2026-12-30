# Preview object bounds and alignment while moving slide objects (shipped)

The first press on a generated slide used to select an object without
starting a move. It was hard to judge which object would move and where
it would land.

## Shipped
- Hover uses the loaded preview bounds before the first click. The source
  editor uses its own hit test and keeps the original press for dragging.
- During a free move, dashed lines mark nearby edges and centres. Paired
  marks show equal gaps between aligned neighbours. The tolerance is three
  screen pixels at any zoom. The guides never change the drop coordinates.
- Escape and pointer cancellation restore the starting box. Container
  insertion markers take precedence over alignment guides.

## Not verified
- Windows desktop interaction and final visual approval.

## Follow-ups
- Native PPTX editing capabilities remain unchanged. Object selection
  across formats is tracked in #1542.
