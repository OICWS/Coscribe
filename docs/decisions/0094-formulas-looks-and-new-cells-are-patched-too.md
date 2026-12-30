# 0094. Formulas, looks and new cells are patched into the workbook too

Status: accepted (batch 45 R2 in #1341; the maintainer chose formulas and formats without row or
column inserts). Extends 0091. Extended by 0097 to new sheets.

## Context

Outside plain values, every edit still rebuilt the workbook. The rebuild rounded dates, dropped a
hidden data label and a chart's own number format, renamed check boxes and cleared a mixed one
(Bugs 158, 160, 192, 198 and 335 in #1609). The comparison missed most of these.

## Decision

- `WriteCells` patches formulas, looks, new cells and new rows with the rules of 0091. A new look
  is added to the end of the style table (`coscribe_xlsx/cell_styles.py`), because every cell names its look
  by number. What the call does not name, such as protection, stays.
- Notes, new sheets, table headings, merged cells, array formulas and formulas that the calculator
  cannot check still use the rebuild.
- The rebuild takes back from the original what the edit does not name (`xlsx/original.py`): the
  exact numbers of cells, the check boxes and the charts, with their points refreshed. This holds
  for every operation, so an edit that has to rebuild loses no more than one that is patched.
- The comparison names a look by what it says, never by its number. It also compares a date closer
  than a millisecond, a chart's number formats, and the chart's style, color and drawing parts.

## Consequences

The patch does not ask Excel to recalculate on opening: it wrote every result that it changed. The
rebuild still asks. Programs differ in the last digits of one moment, so the comparison takes
serials equal to nine decimals as the same; the restored numbers are exact. A new kind of content
that openpyxl drops belongs in `original.py`, not in one operation.

Retired wording: "Formats, new cells, formulas, rows and columns still use the rebuild"
