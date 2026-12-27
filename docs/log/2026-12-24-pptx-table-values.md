# A table cell never shows source code, and bar charts follow the schema (shipped)

Why: row V2 of batch 47 and #1894. A page gave a cell's `text` as an object, and the slide showed
`{'text': '154', 'bold': True}` while the build said it was fine.

## Shipped
- `BuildPresentation` refuses an object or a list where a cell's text belongs, and names the page,
  the table, the row and the column. Numbers, flat styled cells and paragraphs work as before.
- The bar charts of `AddSlideChart` have positive axis numbers, as the schema asks. Their five
  lines are off the list of known faults; equations stay on it, a gap in Microsoft's SDK.
