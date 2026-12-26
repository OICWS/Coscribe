# Count non-text cells under a text exclusion in Excel totals

In a column containing Skip, 7 and Keep, a criterion of `"<>Skip"` counted
only Keep. When the corresponding amounts were 1, 2 and 4, the saved sum
was 4 instead of 6. The edit reported no errors (#2039).

## Changes

- For bounded SUMIF, SUMIFS, COUNTIF and COUNTIFS ranges, the calculation
  copy can exclude the rows equal to ordinary text. The saved formula,
  including a shortened SUMIF range, keeps its original spelling.
- The comparison accepts literal text, text from a plain cell and their
  concatenation. Numbers, wildcards, bare `<>` and all-text ranges keep
  their existing calculation path.
- If a recognized exclusion needs a calculation the verifier cannot
  establish, such as a second wildcard filter over mixed inputs, it marks
  the formula and its dependents unverified. Existing save checks apply.

## Checked

- Microsoft Excel on Windows recalculated and saved synthetic reference
  workbooks. On copies of one of those files, Read and WriteCells preserved
  a count of 2 and a sum of 6 when text 7 became a number. Changing the
  second amount to 12 updated the sum to 16 and its dependent to 162.
- A requested division by zero in a qualifying amount reached the sum
  and its dependent. An error in an excluded amount did not.

## Not verified

- Opening the edited outputs in Windows Excel. The reference files were
  generated independently before the edit. Unequal IFS ranges and general
  computed criteria remain outside this change.
