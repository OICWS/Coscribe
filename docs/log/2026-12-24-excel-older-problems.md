# An Excel edit reports the layout problems it caused, not the workbook's own

Why: after a small edit `WriteCells` listed every layout problem of the sheet as one to fix. The
model then widened columns nobody asked about, and often undid that with a script (Batch 46 T13 in
#1341).

## Shipped
- `findings` of `WriteCells` and `EditSpreadsheet` holds what the edit caused, or made worse. A
  problem the workbook already had is named once in `older_problems`, to be left alone. The same
  check runs on the file from before the edit to tell them apart, and only when something was found.
- A value counts as cut off or `###` only when it is wider than its column with Excel's own margins.
  The check used the larger margin for sizing a new column, so "Account" in a default column and "30"
  in a column Excel had fitted to it were reported. `CheckDocument` shares this and reports less too.
