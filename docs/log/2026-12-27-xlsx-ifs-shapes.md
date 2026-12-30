# Keep Excel errors for unequal SUMIFS and COUNTIFS ranges

An edit to a matching row replaced three existing `#VALUE!` results with
3, 3 and 7. The built-in calculator accepted different range sizes.

## Changes

- For direct rectangular references on known sheets, compare the height
  and width of every criteria range and the SUMIFS sum range. When they
  differ, substitute `#VALUE!` for that call in the calculation copy.
  This lets IFERROR and dependent cells use the error. The saved formula
  keeps its original text.
- Short SUMIF ranges still use their existing expansion. The shape check
  leaves calculated ranges and unresolved names to the existing verifier.

## Checked

- Read and WriteCells on a synthetic workbook saved by Windows Excel kept
  all three errors. Changing an amount from 2 to 12 raised both short
  SUMIF totals and the equal-range SUMIFS total from 7 to 17. The
  equal-range COUNTIFS result stayed at 3.
- In a separate synthetic workbook, 273 recalculated results across 39
  groups matched the Windows Excel reference, including both mismatched
  ranges with a text exclusion. Tests also covered missing caches,
  explicit recalculation and a rebuild.

## Not verified

- Opening the edited outputs in Windows Excel. The reference files were
  recalculated independently before the edits.
