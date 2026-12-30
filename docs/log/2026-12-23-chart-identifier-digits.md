# Keep identifier digits intact when adding an Excel chart (shipped)

Why: Building a chart could turn two distinct text identifiers into the same
number, or strip a code's leading zeros, even though only a chart was requested.

## Shipped
- When converting plotted integer text would lose leading zeros or exceed Excel's
  numeric precision, EditSpreadsheet refuses the chart and names the cell. This also
  covers grouped integers and non-ASCII decimal digits accepted by the chart parser.
  Use it as a category or select the quantity columns instead. Ordinary counts,
  comma-separated quantities and percentages still follow the existing conversion.

## Not verified
- Windows Excel was not tested. The cloud runner verified native staged charts
  but could not acquire the final file-publication lock.

## Follow-ups
- None.
