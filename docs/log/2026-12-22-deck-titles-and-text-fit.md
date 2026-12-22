# Given titles stay on top, text stays in its card, and a deck's theme has its own fonts (shipped)

Why: in the 2026-12-20 benchmark analysis (#1341) generated decks lost points for a small label
line above a title the request had given ("PUBLIC BRIEFING"), and for text drawn over the edge of
its card. Every deck of the own PowerPoint tasks built from pages had such a line on most slides.

## Shipped
- The deck instructions and the PPTX Pages skill: a title the request gives is used word for word,
  as the slide's topmost text; a section's name goes in the footer.
- `coscribe_pptx/text_fit.py`: a warning when a text's lines run out of its own box or the card or
  picture behind it, worked out from font sizes and line breaks, without an office program.
  BuildPresentation, CheckDocument and `coscribe-pptx check` report it.
- CheckDocument: one finding for a deck whose titles have a small line above them.
- A deck built from pages has its title and text fonts as the theme's heading and body fonts
  (before: always Calibri), so what a user adds in PowerPoint matches. `build.json` records them;
  an edit in the Slides panel keeps the theme of a deck built earlier.
