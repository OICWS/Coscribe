# Verify supported whole-column and table conditional totals

Bug 420 in #2065. On main `7ba1f531`, a changed amount feeding a
whole-column or explicit table data-column text-exclusion aggregate
was refused, even with ordinary static data. The existing verifier
requires a finite rectangle, so it never reached its verified
conditional amount calculation.

The new resolver makes finite ranges only in the calculation copy:
it takes the union of the last populated rows across all whole-column
operands, including criteria on different sheets; style-only cells
do not create amounts. Trailing blank amount cells cannot contribute
to the supported amount aggregates. It uses exact table data
coordinates (ordinary named column and explicit #Data column),
excluding header and totals rows. Same-shape rules still apply.
Original formula text and dependencies are unchanged, including a
later edit beyond the previous used row.

Scope is intentionally conservative. A whole-column COUNTIF or COUNTIFS
can count trailing blanks (LibreOffice returned 1,048,575 in one
fixture), so it is not bounded this way. Array results, non-data
table selectors, unproven stretched ranges, and the existing
100,000-cell limit retain refusal. Grouped-numeric spelling
`<>1,234` retains its prior refusal on newly supported extended
ranges; bounded Bug 424 remains open and is not changed here.

Verification:
- Seven new candidate cases failed on main and now calculate correctly.
- Independent LibreOffice reference: whole column, bounded and both
  table data spellings agree for the supported SUMIFS, AVERAGEIFS,
  MINIFS and MAXIFS. Positive-only and negative-only extrema,
  criterion blanks with numeric amounts and amount blanks are covered.
  All 27 computed reference values matched (the whole-column count
  remains refused).
- Twelve actual registered WriteCells/RecalculateSpreadsheet operations
  produced the correct verified temporary candidate, including the
  mixed-data table tests with a deliberately excluded totals row.
  Source formula text stayed unchanged. This cloud's unchanged Linux
  publication lock could not create its abstract local socket, so
  successful on-disk publication is still for normal lock-enabled CI.
- Named refusal tests preserve every source byte, and shape mismatch,
  multi-filter, group-number and original range-dependency regressions
  are included. No save-check or dependency-gate changes.

Not verified: native Excel on Windows. This is a bounded support
improvement, not general structured-reference or full-column criteria
support.
