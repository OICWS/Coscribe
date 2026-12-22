# Use basic fonts in native chart text on PowerPoint download (shipped)

Why: the basic-fonts download changed custom fonts in slide text but left custom chart
fonts in the same file. A recipient without the original font still needed a fallback.

## Shipped
- The existing font substitutions also cover native chart XML. Tests exercise chart titles,
  axis labels, a face already on the basic list and ordinary text on the same slide.
- The download keeps the source deck, chart values, relationship targets and embedded workbook.

## Not verified
- Native Windows PowerPoint rendering and installed fonts were not tested.

## Follow-ups
- None.
