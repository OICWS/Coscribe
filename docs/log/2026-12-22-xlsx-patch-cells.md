# Save new cell values without rebuilding the workbook (shipped)

Why: changing one label through openpyxl rounded other numbers and lost what openpyxl does not know,
so the edit was refused or went to a copy (Bugs 43, 44 and 65 in #1609; batch 43 B1).

## Shipped
- `WriteCells` patches plain values into cells the file already has (decision 0091). The samples of
  Bugs 43, 44 and 65, explicit empty text and partly bold text save in place. Every part but the
  sheet, and a chart that shows the change, keeps its bytes.
- Widening one column no longer rounds the widths of the others to six digits, which made the
  comparison refuse the save (Bug 190).

## Checked
- 61 edits (a text and a number) on 43 sample workbooks (Apache POI and others): 57 are patched. 13 that went to a copy and 13
  that were refused now save in place, and none got worse. Every value equals the rebuild's.
- 163 formula results changed in full recalculations of these files, and the dependency check named
  all of them.
- Time is about the same: 1.4 s against 1.5 s for 4,000 rows with 8,000 formulas.

## Not verified
- No patched file was opened in Excel.
