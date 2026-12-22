# Refuse chart tables whose series names collide

A pipe table names each data series by its header. Two headers both named
`Revenue` silently combined the values from both columns into one series.
For the rows North (10, 50) and South (20, 60), the saved chart's editable
workbook associated 50 with South and left 20 and 60 without categories.

The shared parser now asks for distinct series names before constructing the
chart. Only the data columns are compared; the category header need not be
unique. Existing native charts with equally labeled but independently indexed
series do not go through this parser and are left unchanged.

Checked the saved Word chart XML and its embedded workbook, rejection without
publishing for bar, line and pie charts, and preservation of an existing
chart with repeated display labels. No native Windows Word run.
