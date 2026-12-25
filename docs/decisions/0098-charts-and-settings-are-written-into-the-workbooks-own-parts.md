# 0098. Charts and settings are written into the workbook's own parts

Status: accepted (Bugs 400 and 401 in #1898, batch 48 W1 in #1341). Extends 0091, 0094 and 0097.

## Context

`EditSpreadsheet` rebuilt the whole workbook for every operation. A chart next to a title in mixed
formats sent the result to a copy without those formats. A new sheet also went into a workbook whose
structure the user had locked, which Excel does not allow.

## Decision

- openpyxl still carries out each operation, so its meaning and its refusals stay in one place.
  Then only what the operation names is written into the file: a new sheet, a chart with its anchor,
  a tab color, columns, rows, frozen panes, merged cells, rules, choices, print setup and names.
- These are patched only where no formula result can change. Rebuilt as before: hidden rows in a
  workbook with `SUBTOTAL` or `AGGREGATE`, a name or print area that a formula uses, a new sheet,
  name, size or merge in a workbook that asks for its own state (`INDIRECT`, `CELL`, `INFO`), merged
  cells that lose what is in them, a chart in a group, a digital signature, check boxes, and a
  renamed or deleted sheet.
- The same comparison as for a rebuild runs on the result. A change that nobody asked for sends the
  edit to the rebuild.
- A workbook with a locked structure refuses a new, renamed or deleted sheet from both write tools
  and names the lock. It can still be edited otherwise.

## Consequences

The patch does not calculate the workbook again and does not ask Excel to. A sheet that is added
before the others leaves the same sheet open as before; the rebuild opens another one.
