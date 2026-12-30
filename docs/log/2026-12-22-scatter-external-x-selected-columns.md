# Keep an explicit scatter x range when choosing y columns (shipped)

Why: Selecting pressure from a table and separately supplying elapsed time
could plot pressure against the table's first column instead.

## Shipped
- Bind selected scatter y series, in order, against the specified x range.
  Without a separate x range the first source column still supplies x.
  Reject row-series requests with conflicting column selectors rather
  than silently ignoring them.

## Not verified
- Native Windows Excel rendering; tests inspect the saved series and caches.

## Follow-ups
- None.
