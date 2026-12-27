# Use the actual worksheet name in chart previews

Worksheet references double literal apostrophes inside quotes. The workbook
preview used that escaped spelling to look up chart categories and values,
so a chart based on `O'Brien` could appear empty or show data from a
different sheet named `O''Brien`. Decode the worksheet name when collecting
referenced sheets and when reading series. The source workbook is not edited.
