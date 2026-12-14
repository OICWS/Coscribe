# Typing in a slide moves no other text (shipped)

Why: in a deck built from SVG pages, double-clicking any text to edit made every text on the slide
shift or change size, and leaving the text flashed the old picture back (#1382). The editor showed
the browser's whole drawing of the slide over its picture as soon as typing started, and the two
placed lines differently.

## Shipped
- While one text element is typed into, only its box (its text and a margin) shows the editor's
  live drawing; the rest stays the slide's picture. When typing ends with a change, the box stays
  live until the picture with the change has loaded and the slide is read again (or 10 s pass).
  A drag, a table, any other change or text a container lays out still shows the whole drawing
  (`frontend/src/components/slides/useTypingWindow.ts`).
- The editor reads `line-height: normal` as the compiler does (1.32) and moves each text to the
  first baseline the slide's picture has, which `slide_parts` now returns per text element
  (`sectionDom.ts`, `engine/view_edit.py`).
- The panel's drawing of a section puts a text's first baseline where PowerPoint does (the
  emitter's rule in `text_baseline.py`), so a converted slide's text stays where its SVG page had
  it, and draws a converted text's hard line breaks on separate lines (`engine/section_view.py`).
- A Latin run split out of a CJK line keeps the line's fonts in the section instead of
  `font-family: Arial`, so the panel draws "18.4%" in the line's font as the page did; PowerPoint
  still takes Arial for it from the latin slot (`engine/svg_to_section.py`).
- Tests: `tests/test_deck_view_baselines.py` (baselines within 1 px of the page, two-line text,
  the split run's fonts, `slide_parts` baselines) and three cases in `sectionDom.test.ts`.

## Not verified
- In a real browser or the Windows desktop app: the window around the typed box, the hold until
  the new picture, and the baseline alignment. This cloud environment cannot run a browser; the PR
  lists the screenshots to take.

## Follow-ups
- Options 2 to 4 of #1382 (easier editing in PowerPoint, decks edited in PowerPoint rejoining
  co-editing, "Ask coscribe" on the format bar), on hold.
