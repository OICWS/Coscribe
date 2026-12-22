# Excel edit checks include repeat print columns

Why: an edit to a cell could also change which columns repeat on every printed
page without the receipt reporting the extra change (Bug 50 in #1609).

## Changed
- Excel comparisons report a change to repeat print columns as a print change on
  that sheet, alongside the existing repeat-row and print-area checks.

## Checked
- A declared cell edit keeps a clean receipt when another sheet's repeat
  columns stay the same. Changing those columns is reported as collateral.
- The check leaves both input files unchanged. Native Excel printing was not tested.
