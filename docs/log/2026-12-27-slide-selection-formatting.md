# Keep selected words and their formatting in the SVG page (shipped)

A formatting selection can split one run into several. Converting the
page to an HTML section for that edit loses the named groups (#2083).

## Shipped

- The page editor can save bold, italic, underline and colour selections
  as spans of the original SVG text. It checks the words and the style of
  each character, the measured text frame and the untouched neighbours.
- When the toolbar changes a whole box, the same character check handles
  its weight and slant. The other paragraph and box properties must match.
- Splitting a mixed Chinese and Latin run keeps its proofing language and
  East Asian font. A subsequent selection can split it again.
- A colour or underline across a uniform font keeps the exact original
  frame. The emitter measures the whole line before assigning run colours.
- The tests include two selections, grouped Q3 figures and an unexpected
  compiler change between planning and publication.

## Not verified

- Office: inspect the selected text and group movement in Windows PowerPoint.

## Follow-ups

- #2083 covers changes to the size of a text box's type, charts and other edits.
