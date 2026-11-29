# Reading a deck says to change only what was asked (shipped)

Why: in OfficeVal dev tasks 060, 069 and 073 the person asked for one change to an existing deck:
make slide 4's picture fill the page, match boxes to one another, or apply the edits a picture
marks. The agent made that change and then restyled the slide's other titles, bullets and boxes
with scripts. The tasks' checks take points off for each change nobody asked for, so the three
scored 0, 0.11 and 0. None of the runs loaded the PPTX Editing skill, which already says to change
only what was asked: the agent went from `read_pptx` straight to scripts.

## Shipped
- `read_pptx`'s result ends with one paragraph. It says to change only what the person asked for,
  that every other shape keeps its text, font, size, colour and position, and that the PPTX
  Editing skill names the tool for each edit. It follows the note `read_xlsx` gained for charts
  (`docs/log/2026-11-28-xlsx-chart-in-workbook.md`). The prompt is not touched.
- One run each on `deepseek-flash` ($0.23 for the three):

  | Dev task | Before | After |
  |---|---|---|
  | 060 | 0 | 0.45 |
  | 069 | 0.11 | 0.36 |
  | 073 | 0 | 0 |

  073 now makes the asked changes, but it still moves shapes the picture leaves alone, and those
  penalties outweigh the points.

## Not verified
- Repeated runs: each number above is one run.

## Follow-ups
- 073: when a picture marks the edits, the agent should touch only the marked shapes. A check
  that lists the shapes an edit moved, against the deck as it came, would show it what it
  changed.
