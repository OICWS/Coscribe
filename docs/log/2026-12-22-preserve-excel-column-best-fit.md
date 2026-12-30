# Keep Excel column best-fit settings when another column widens

WriteCells widened the requested column but rebuilt other column definitions
without the workbook's best-fit flag. The change could also go unreported
since the comparison engine read those same incomplete column properties.
Carry the existing flag in the shared column span. This does not turn on
best-fit or change how the requested column's width is calculated.
