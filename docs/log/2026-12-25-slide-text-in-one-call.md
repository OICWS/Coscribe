# One call changes paragraphs, notes and cell fills (shipped)

Why: row W2c of batch 48 in #1341 and Bug 402 in #1898. A new paragraph, bold on one paragraph or a
table cell's fill needed a script, and each slide's notes took a call of their own.

## Shipped
- An entry of `EditSlideText`'s `edits` can add a paragraph before or after another one, in that
  one's format; change, colour, embolden or remove one paragraph; and set, extend or correct the
  speaker notes. A paragraph is named by some of its words. Where several fit, or none, the call
  is refused and says which ones it found. The tool's own parameters stay the same.
- `content` takes list levels from the indent. Without an indent each line keeps the level at its
  place, and the result lists the levels. `Read` shows them, so a list read and written back stays
  as it is (Bug 402).
- `content` also fills a body that the slide's layout has and the slide itself lacks, unless
  something stands in its place.
- `EditTableCells` takes `fill_color` beside or in place of `text`.
- Paragraphs are not added to or removed from a text whose paragraphs are animated one by one: the
  animation counts them. The message says so.

## Not changed
- Moving a paragraph and the outline of a text box stay with scripts.
- `WritePresentation` and `FillTemplate` still put every bullet on the first level.

## Not verified
The changed decks in real PowerPoint. They were drawn with LibreOffice.
