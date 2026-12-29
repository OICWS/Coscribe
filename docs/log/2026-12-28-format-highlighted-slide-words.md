# Format the highlighted words on a slide (shipped)

Chromium could report an empty selection in the window even when the slide
showed five selected letters. The format bar then changed the entire text
box. Typing a custom colour could also move the selection (#2083).

## Shipped

- The toolbar reads the selection inside the text being edited. Bold,
  italic and underline apply to the selected words. The colour picker keeps
  the range when focus moves into its input.
- The range has to remain inside the same live text element. A click on a
  box without highlighted words still changes the whole box.
- Four browser tests check the exact saved page, including the adjacent
  digits and another text box.

## Not verified

- The Windows desktop shell. The browser runs used Chromium on Linux.

## Follow-ups

- #2083 tracks the slide writer that keeps these selections in SVG.
