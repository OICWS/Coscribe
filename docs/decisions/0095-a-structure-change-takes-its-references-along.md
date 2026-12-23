# 0095. A structure change takes its references along, or is refused

Status: accepted (batch 45 R3 in #1341). Builds on 0084, 0090 and 0094.

## Context

openpyxl changes one object and leaves everything that names it. A renamed sheet left its old name
in formulas, names, charts and check boxes, and another sheet could take that name later (Bugs 293
and 317 in #1609). New table headings left the old column names in place (Bug 327).

## Decision

- Sheets are renamed in the package, in every part at once, before openpyxl opens it
  (`xlsx/sheet_names.py`). All renames of a call come first, and the operations before a rename
  then use the name the sheet has at the end. So no operation can meet another sheet of that name.
- A sheet to delete first gets a private name. Whatever still has that name in the finished file
  depended on it, and the call is refused with a list of these places. Excel would write `#REF!`.
  A range of sheets such as `Jan:Mar!A1` depends on the sheets between its ends in the same way.
  What uses a table on the sheet depends on it too.
- A new table heading renames the table's column and every formula that uses it, except the
  formulas of the same call, which already use the new headings (`xlsx/table_headings.py`).
- Making a chart changes no cell. Numbers written as text are refused with their cells named,
  because Excel plots them as 0 and only the caller knows whether they are quantities or codes.
- What Excel cannot store as asked is refused before writing: overlapping merged cells, a list
  choice with a comma, and a whole number that a cell cannot hold exactly.

## Consequences

A name, chart or PivotTable that reads the sheet has to be changed before the sheet can go. An
INDIRECT that builds the sheet's name from parts, or changes it with a function, stops a rename and
a deletion (`xlsx/text_addresses.py`). One that takes the name from a cell stops them when its
result in a cell would change. A defined name, a rule or a list has no result to compare, so there
it stops them whenever the formula does not show the sheet. A new heading is refused when INDIRECT
may read the old one from a cell or puts it together, also with a function such as CHAR, but not
when another formula makes that text. Where the address can be worked out from texts and cells, only
its own sheet or table counts. An address kept in a defined name is read there, for HYPERLINK too. A HYPERLINK that builds its target from cells is not followed, as in Excel.

Row and column inserts are still not offered. They have to move references in the same way.
