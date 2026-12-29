# Keep the anchor when changing slide text (shipped)

Changing the length of a centred or right-aligned text also moves the
text box's left edge. Treating that edge as fixed caused a save as an
HTML section and could break up card groups (#2083).

## Shipped

- For an edit to the words, the expected left edge follows the original
  alignment point, any requested movement and the newly measured width.
  The section and native slide still have to pass the position checks.
- The regression tests cover monthly labels, a page number, titles, an
  unexpected compiler shift before and during publication, exact undo,
  a rebuild and the neighbouring slide's picture.

## Not verified

- Office: check centring and group movements in Windows PowerPoint.

## Follow-ups

- #2083 covers partial formatting, text size and further edit types.
