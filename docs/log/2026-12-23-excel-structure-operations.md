# Excel structure operations take their references along (shipped)

Why: a rename, a new table heading or a repeated setting left the rest of the workbook pointing at
the old state, and the save reported success (batch 45 R3, 13 bugs in #1609).

## Shipped
- Renaming a sheet updates formulas, names, print areas, charts, lists, conditional formats, links,
  tables, PivotTable sources and check boxes, also when sheets trade names (Bugs 232, 293, 317).
- Deleting a sheet that something still uses is refused, and the message lists the places.
- A new table heading renames the table's column and the formulas that use it (Bug 327).
- For these three changes, INDIRECT and links inside the workbook have one rule: an address in one
  text follows, one in a cell is read, and any address that a formula builds is refused before
  writing. So a workbook with a harmless built address (`INDIRECT("B"&A1)`) is refused too.
- Refused before writing: overlapping merged cells (Bug 295), a list choice with a comma (Bug 245),
  a whole number Excel cannot hold (Bug 179), and a list of ticked items over a changed helper
  cell (Bug 298).
- Corrected: error codes in a CSV file stay text (Bug 152), fit to width keeps the page break
  setting (Bug 261), panes can be frozen again (Bug 284), a name is one name in any letter case
  (Bug 287), and one column of a group can change (Bug 325).
- A number keeps all its digits when the workbook is rebuilt, for example for a note. Before, a
  whole number of 17 digits could change by 2 without a warning (the rest of Bug 179).
- A chart no longer turns text under it into numbers (Bug 289). It names those cells instead.
  #1907 still turned ordinary counts into numbers. Now it leaves them to the caller as well.

## Checked
- 62 of the first 69 new test cases fail without the change.
- Random formulas that build the address of the changed sheet or table in many ways: only one plain
  text is followed, and all others are refused (`tests/test_xlsx_address_search.py`).
- 39 sample workbooks: a rename was saved wherever a column width was, 34 of 39. In 25 of them the
  first sheet was deleted: 17 went through and 8 were refused, 6 of these because of names, charts
  or a PivotTable that used the sheet.

## Not verified
- No changed workbook was opened in real Excel.

## Follow-ups
- Accept more addresses that can be proved harmless: those a formula builds, and those with the name
  of another file that has a sheet or table of the same name.
- The calculator answers `#REF!` for a sheet name in another letter case (`sales!A1`), which Excel
  accepts.
