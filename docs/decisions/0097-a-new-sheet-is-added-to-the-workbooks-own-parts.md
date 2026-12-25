# 0097. A new sheet is added to the workbook's own parts

Status: accepted (Bug 399 in #1898, batch 47 in #1341). Extends 0091 and 0094.

## Context

`WriteCells` creates a sheet that does not exist yet. That rebuilt the whole workbook, and the
rebuild loses titles in mixed formats, page headers, sheet protection and custom data. The result
went to a copy, so the user kept an undamaged file only without the new sheet.

## Decision

- A new sheet is an empty part of its own, listed last in the workbook, its relationships and its
  content types. Its cells then follow 0091 and 0094, together with edits of other sheets in the same
  call. Its sizes and margins are left to Excel's defaults.
- A formula that already named the missing sheet counts as reached and gets a new value.
- A workbook with a formula that counts the sheets (`SHEETS`, `SHEET`) is rebuilt, because no
  address in it shows that input. So is a new sheet with a note.
- What the patch cannot settle keeps the copy and its message. Kinds of workbooks are not proved
  safe one by one.

## Consequences

`EditSpreadsheet` still rebuilds, also when it adds a sheet or puts a chart on a new one. The list
of sheets in `docProps/app.xml` stays as it was; Excel writes it anew when it saves.

Retired wording: "Notes, new sheets, table headings"
