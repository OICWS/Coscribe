# Recalculated Excel results equal Excel's, or their cells are named

Why: after an edit some saved results were not the ones Excel shows, with a clean receipt (Batch 47
V7 in #1341, bugs 202, 226, 330, 338 and 344).

## Shipped
- An array formula that fills a range gets every result written, not only the first. A write to
  part of such a range is refused, as in Excel. The comparison sees the filled cells as results.
- `SUBTOTAL(9, ...)` and its relatives leave out the rows a filter hides, and still count rows
  hidden by hand. A file marks both alike, so every hidden row in an active filter's range counts
  as filtered, unless a total saved in the file shows otherwise; then the total is named.
- `tools/office/xlsx/calc_limits.py` names what the calculator cannot settle, with every formula
  that reads it: a result that precision as displayed would round, an array formula whose results
  no longer fit its range, and a subtotal over rows hidden in both ways. An edit that reaches one
  is refused and the file stays as it was.
- `Table[[#Data],[Column]]` counts as the plain column when a saved total is kept.
- The check for a typed number between formulas no longer takes a text that begins with `=` for a
  formula.

## Not done
- A workbook set to precision as displayed is not calculated with rounded steps.
- A dynamic array that needs more or fewer cells after an edit is refused, not resized.
