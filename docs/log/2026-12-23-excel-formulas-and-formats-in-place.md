# Save Excel formulas and formats without rebuilding the workbook (shipped)

Why: one edit rounded dates, dropped chart settings and changed check boxes that nobody touched, and
the check of the result did not notice (Bugs 43, 158, 160, 192, 198 and 335 in #1609; batch 45 R2).

## Shipped
- `WriteCells` saves formulas, formats, new cells and new rows in place (decision 0094). Only the
  sheet, the style table and a chart that shows the change get new bytes. Notes, new sheets, and
  row and column inserts still rebuild.
- An edit that rebuilds puts back the exact numbers, check boxes and charts it does not name, for
  every operation of `EditSpreadsheet` as well.
- The comparison names a style by what it says and not by its number, and it now sees a changed
  moment below a millisecond, a chart's number format and a chart's style parts.
- A new cell is no longer refused in a workbook that spells its general format in its own way.

## Checked
- One workbook with all the named content goes through 12 cell edits and 14 operations, each saved
  in place where possible and rebuilt. Before the change 52 of the 53 cases failed.
- 72 edits (a formula, a format, a new cell) on 24 sample workbooks: 63 are saved in place and changed
  only the parts named above. 9 are refused, as before, because the built-in calculator cannot
  check their formulas. Time is the same as with a rebuild (75.6 s against 75.9 s for all).
- The maintainer opened one patched workbook in Excel on Windows: no repair message, and the
  formulas, dates, formats and chart are right.

## Not verified
- A formula cell whose saved result is missing still needs the calculator, also for a new format.
