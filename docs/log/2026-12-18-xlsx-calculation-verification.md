# Verify Excel formula caches before accepting recalculation (shipped)

The calculator could silently change dates or replace protected totals with
errors after an unrelated edit.

## Shipped

- Excel edits stop before replacement when the calculator returns `#ERROR!`
  or the workbook uses 1904 dates and has formulas. The latter check covers
  every formula because unformatted numbers can depend on dates. The tool
  names unverified cells and warns against reporting or predicting their values.
- Edit receipts separate new formula errors from allowed recalculations.
  Unchanged errors stay quiet on edits. Explicit recalculation still reports
  all current errors. See [decision 0084](../decisions/0084-verified-office-edits.md).

## Not verified

Desktop Excel and live model responses.

## Follow-ups

PivotTable state and one-time refresh remain in #1549 stage 5b.
