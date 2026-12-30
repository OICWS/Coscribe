# Allow arithmetic independent of the 1904 calendar (shipped)

An ordinary multiplication in a 1904 workbook could stop an edit because the
calculator uses the 1900 calendar.

## Shipped

- The Excel calculator checks formula inputs on 1904 workbooks. A formula
  with independently resolvable numeric inputs can update its saved result.
- Date values, date functions and their dependents remain unverified. Unknown
  dependencies also stop replacement. The 1900 path keeps its existing behavior.
- An unrelated date warning does not invalidate an unchanged table result.

## Not verified

Desktop Excel and live model use.
