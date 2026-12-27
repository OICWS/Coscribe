# Excel files follow the schema for fonts, joined pies, scatters and pivots (shipped)

Why: row V2 of batch 47 and #1895. Microsoft's schema check (V1) found four faults in the workbooks
the tools write. All four come from openpyxl, which orders or names something its own way.

## Shipped
- `coscribe_xlsx.write_in_schema_order` corrects openpyxl's own lists once for the process: a
  font's settings in the schema's order, the type of a pie of pie first, no relationship id on a
  pivot table. It runs before a workbook is read, so the comparison before a save sees one order.
- A new scatter chart states its style (`lineMarker`; the series still show points only).
- The four faults are off the known list and its budget is 11.

## Not verified
Excel itself opened the old files as far as we know; row V3 opens the new ones in it.
