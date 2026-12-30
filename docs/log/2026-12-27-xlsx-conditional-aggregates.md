# Count numeric condition cells in averages and extrema with a text exclusion

After an amount changed from 2 to 3, a sheet with two numeric group codes
and two text labels saved 4 for both averages, the maximum and the minimum.
The criteria excluded one label. The three qualifying amounts were 3, 4 and 10.

## Changes

- Use the same bounded criteria checks for AVERAGEIF, AVERAGEIFS, MAXIFS
  and MINIFS as for SUMIF, SUMIFS, COUNTIF and COUNTIFS. Only the temporary
  calculation copy gets replacement formulas.
- Keep zero amounts and ignore text and empty cells. Substituting zero for
  an excluded row would change the denominator or introduce a false
  minimum or maximum. A single cell with no qualifying number yields
  `#DIV/0!` for an average and zero for an extremum.
- AVERAGEIF reads a rectangle starting at the first amount and matching
  the size of its criteria range.
  Unequal direct IFS ranges yield `#VALUE!`. A text exclusion that the
  verifier detects but cannot calculate blocks the affected write.

## Checks

On generated sheets, Read and WriteCells followed by reopening the file
gave 17/3 for both averages, 10 and 3 for the extrema, and unchanged
sum and count results of 17 and 3. LibreOffice independently calculated
the same results from an uncached workbook. Tests cover existing and
missing caches, dependent formulas, negative amounts, genuine errors,
recalculation, rebuilds, and preservation of formula text and other parts.

## Boolean amounts

With TRUE, FALSE and 7 on qualifying rows, Linux LibreOffice returned
8/3 for both averages and 0 for MINIFS. Ignoring the Booleans would
give 7 for all three. Microsoft's [AVERAGEIF](https://support.microsoft.com/en-us/excel/functions/averageif-function)
and [AVERAGEIFS](https://support.microsoft.com/en-us/excel/functions/averageifs-function)
notes differ on Boolean cells. The [MINIFS](https://support.microsoft.com/en-us/excel/functions/minifs-function)
and [MAXIFS](https://support.microsoft.com/en-us/excel/functions/maxifs-function)
notes do not specify how to handle a Boolean amount.

After calculation the verifier checks the actual amounts, including
formula results. For a rewritten average or extremum it refuses to save
if a qualifying amount is Boolean. A rejected write names the unverified
formulas and leaves the workbook unchanged. Excluded Boolean amounts,
Boolean conditions with numeric amounts and existing SUMIF and SUMIFS
behavior were checked separately. Windows Excel was not run.
