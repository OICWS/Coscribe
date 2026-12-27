# Include numeric rows when a conditional formula excludes a product code

A criterion such as `"<>INV-2026-001"` excluded numeric rows as well as the
named code. After an amount changed from 2 to 3, the workbook saved a sum
of 4 instead of 17, even when the previous saved value was correct.

## Changes

The Excel calculator now checks the whole operand before treating a date-like
fragment as numeric or date syntax. Labels containing those fragments use
the existing bounded text comparison for sums, counts, averages and extrema.
Only the temporary calculation copy changes. The saved formulas keep their
original text, including a criterion assembled from a cell.

## Verification

Registered edits and explicit recalculation of synthetic workbooks agreed
with LibreOffice on the reported codes. Tests also cover real dates,
numeric and wildcard criteria, a dependent formula, absent and existing
caches, and unchanged workbook parts. An unverified computed criterion
or a qualifying Boolean amount for a rewritten average or extremum still
blocks the affected save.

## Not verified

Windows Excel was not run. The comparison does not establish how Excel
interprets every locale-specific date or number.
