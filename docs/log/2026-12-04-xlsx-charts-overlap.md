# Excel: charts that hide each other are reported (shipped)

Why: OfficeVal 097 asks for a chart beside each of sixteen survey questions. After #1204 the
charts had data (0.89), but each was anchored at its question's row while taller than the rows
to the next question, so every chart hid part of the next: 7 of the 62 points lost.

## Shipped
- `modify_xlsx`'s findings name two charts on a sheet that overlap and how many rows each covers.
- The findings read a chart's size from its anchor, as a saved file holds it. Before, a chart
  read back from the file was measured at openpyxl's default size, whatever its `size`.

## Not verified
- In Excel itself: the rows a chart covers are estimated from the column widths and a default
  row height, as the existing "chart covers filled cells" finding already does.
