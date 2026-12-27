# Show fractional seconds in the Excel attachment preview (shipped)

Distinct events in the same second displayed identical timestamps: a workbook
showing 15:04:05.123 and 15:04:05.789 showed both as 15:04:05.000 in the grid.

## Shipped
- Render unquoted `s.0`, `ss.00`, and related formats up to three decimal
  places from the cell time. Preserve quoted or escaped literal zeros and the
  original value bar. Previewing does not write to the workbook.
- For a short format that would round across a second, show the stored
  fraction instead of guessing at a different event time or date.

## Not verified
- Native Windows Excel rounding at second or day boundaries. The full-precision
  fallback there is deliberate; it does not claim a match with native Excel.

## Follow-ups
- None.
