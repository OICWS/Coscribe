# Keep native Excel totals with INDEX and SUMIF

Changing a label could replace a saved total and its dependents with `#VALUE!`
even when the label was outside the range. A SUMIF with only the first sum
cell could also lose its total when an amount changed (Bug 44 in #1609).

## Changes

- `WriteCells` includes the rectangle from the start cell to every possible
  endpoint of a local, static INDEX range. It also follows the row and column
  inputs and their precedents. A patch keeps the native formula and result
  when the edit reaches none of those cells (decision 0091).
- For a bounded SUMIF such as `SUMIF(A4:A8,"OPEN",B4)`, the patch gives the
  calculator the full sum range B4:B8. The saved formula keeps B4. A rebuild
  or explicit recalculation without this expansion refuses to replace the
  file or write a guarded copy.
- The built-in calculator cannot verify this use of INDEX. An edit to an
  existing XLSX that requires recalculating it, a full rebuild or an explicit
  recalculation stops before replacing the workbook or saving a copy.
  A real error in an ordinary dependent still appears in the receipt.

## Checked

- On a synthetic workbook, editing H3 through Read and WriteCells kept 53 and
  159 in the verified stage and the reopened file. A changed amount or cutoff
  caused a refusal and left the source intact.
- With the same tools, changing an eligible amount from 41 to 61 updated
  the SUMIF and its dependent from 87 and 435 to 107 and 535. Editing a
  nonmatching amount or a label kept both results. Tests also check the
  last amount, an explicit full range and an error masked by IFERROR.

## Not verified

- Opening the result in Microsoft Excel on Windows.
