# Skip hidden cells in Excel width findings (shipped)

A hidden helper column or a hidden row could produce a visible truncation
error and a suggestion to widen the column, even though the cell doesn't print.

## Shipped
- Skip width-only checks for explicitly hidden rows and columns with zero
  displayed width, including grouped hidden columns.
- Keep width checks for visible cells and formula-error checks for all cells.

## Not verified
- Native Windows Excel.

## Follow-ups
- None.
