# Keep a pie of pie across cell edits (shipped)

A second save failed because openpyxl left a field descriptor in place of the
connector lines it had parsed. This affected both default and named wedges.

## Shipped

The Excel reader keeps the parsed lines on a projected pie. A regression
writes two successive source values through WriteCells and checks the chart,
split, connector lines and combined label after each save. This completes
the [named slice follow-up](2026-12-17-combined-pie-slice.md).

## Not verified

Visual rendering in desktop Excel.
