# Every reader of a deck finds the same text (shipped)

## Why

Read, Grep, CompareDocuments, CheckDocument and the leftover-text check
each walked a slide their own way. One missed groups, one tables, one
charts, and a single `#N/A` in a chart hid a whole deck (#1609, #1898).

## Shipped

- `coscribe_pptx.slide_text` reads a slide once for all of them: groups,
  tables, charts, SmartArt, shapes saved in two versions, and notes.
- Charts are read as stored: a title taken from a cell, axis titles,
  every level of a category, dates as dates, an error value as itself,
  and values that have no label.
- A part that can't be read is named and the rest is kept. Grep lists
  the file under `partly_searched`, and CompareDocuments names the part
  in `not_compared`.
- CompareDocuments now reports a changed chart title, chart value or
  note.
- The number check warns when the source files have a number only with
  the other sign. A hyphen that can be a range or part of a name, and
  brackets, are left alone.
- A chart's sheet is found whatever the case of its name.
- Template reading finds logos in groups, reads both ways to write bold,
  and reads preset theme colours and what a theme does to a colour. A
  colour it can't work out is empty instead of wrong.

## Not verified

The theme colours next to PowerPoint on Windows.

## Follow-ups

- Embedded objects and the newer chart kinds (waterfall, treemap) are
  named, not read.
- The font check covers text on slides, not text drawn by a layout.
