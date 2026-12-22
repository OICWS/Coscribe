# 0091. Plain cell values are patched into the workbook

Status: accepted for this one kind of edit (batch 43 B1 in #1341). Narrows 0011 and builds on 0090.
Whether more kinds follow is the maintainer's decision (B2).

## Context

openpyxl rebuilds the whole workbook to change one cell. It rounds numbers nobody touched and drops
what it does not know, so an edit of one label was refused or went to a copy (Bugs 43, 44 and 65 in
#1609).

## Decision

`WriteCells` changes only the affected parts when every new value is plain and goes into a cell the
file already has: the sheet, the results of the formulas the new values reach, and the chart caches
that show them. Every other member of the package keeps its bytes.

- What a formula reads comes from its text (`xlsx/affected.py`). A formula whose inputs its text
  does not settle, such as `INDIRECT`, always counts as affected. The set may be too large. It
  can be too small only for an add-in or a macro.
- The affected formulas are calculated from the saved values of all others. An unknown function
  matters only where the edit reaches it. An add-in or a macro can read cells that its call does
  not name, so its kept result is listed in `recalc.unchanged`, as the rebuild does.
- What the patch cannot settle, such as an affected array formula, a label shape or a control that
  shows the cell, or a formula the calculator cannot check, goes to the rebuild, with its checks
  and its refusals. Nothing is estimated.
- The saved file passes the same comparison and receipt as every other edit (0084, 0090). If it
  does not, the workbook is rebuilt.

## Consequences

There are two ways to save a workbook. Formats, new cells, formulas, rows and columns still use the
rebuild. A saved value of a formula that the edit does not reach stays as it was, also when it was
out of date before.
