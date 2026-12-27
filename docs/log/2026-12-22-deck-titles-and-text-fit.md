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

## Measured (`opencode:deepseek-v4.1-flash`, before and after on the same day)
- Slides with a small line above the title, first builds of the own PowerPoint tasks: 101 of 109
  before, 1 of 108 after; in a second round of six tasks 39 of 44 before, 0 of 44 after.
- DocOps l3_021: 3 of 6 checks before, all 6 (passed) after. l3_026: 3 of 7 before, 6 of 7 after; it
  still lacks a native table on one slide. l3_002 is unchanged at 2 of 5: its font and author are
  named only in a file the harness withholds because it holds the answers.
- OfficeVal 070, three runs each: 0.81, 0.81, 0.00 before; 0.52, 0.76, 0.90 after. In the one after
  run read in full, CheckDocument was not called, so the overflow check played no part.
- Blind judge (same model, decks side by side, one to three rounds) on the 15 own tasks: mean 4.36
  before, 4.34 after. By deck it moved both ways, by up to 1.2.
- Cost and time of the 15: $0.55 and 3,847 s before, $0.62 and 5,184 s after. The second round of
  six went the other way ($0.18 and 1,638 s; $0.14 and 991 s), so the difference is run to run.

## Not verified
- Microsoft PowerPoint's own line breaks: the overflow estimate was compared with LibreOffice only.

## Follow-ups
- A title frame can be slightly narrow for LibreOffice, which wraps a title placeholder even when
  wrapping is off, so the preview shows its last character on the line below (seen on own task 03).
