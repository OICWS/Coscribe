# Keep Excel results when only unrelated cells changed (shipped)

An edit to an item name could fail because the calculator could not recompute the
summary formulas that read the table's other columns.

## Shipped

- The Excel tools retain a saved formula result when the formula and its direct
  and transitive inputs are unchanged. Table references resolve to the original
  row or data column. The edit reports these cells in `recalc.unchanged`.
- Changing a dependent quantity or losing a table binding keeps the refusal.
  Missing caches, unsupported references and unresolved inputs remain unverified.
- The read-only workbook check uses the same test on a private copy.

## Not verified

Interactive desktop Excel and live model use.
