# Frame the lines of selected slide text (shipped)

The source editor outlined the full saved box even when its text occupied
one line. The resize squares and the format bar could cover nearby text.

## Shipped
- The selection follows the rendered lines across the authored column.
  Dragging, saving and comment anchors still use the original object box.
- Free text has four visible corners and four draggable edges. Typing and
  text inside a layout container have no resize handles.
- The text bar favours the side with less overlap, keeps that side while
  typing and moves secondary commands into More in a narrow view.

## Not verified
- Desktop and Windows visual review. Browser checks used Chromium on Linux.

## Follow-ups
- Concurrent deck editing remains tracked separately in #1382.
