# Excel check boxes linked to cells (shipped)

Why: "tick a label and it shows on the right" (OfficeVal 082) needs a check box a person can
click, linked to a cell a formula reads. openpyxl cannot write form controls and drops them on
every save, so the agent typed "□" into the labels instead and scored 0.17.

## Shipped
- `modify_xlsx`'s `checkboxes` op (`tools/office/xlsx/form_controls.py`): a form-control check
  box in each cell with text of a range, row by row, each linked to the next cell down from
  `link` (TRUE or FALSE), the cell's text indented past the box. It writes the parts Excel
  writes: a VML drawing, a `ctrlProps` part per box and the sheet's `<controls>` anchors.
- Check boxes stay through later saves: before openpyxl saves a workbook, a sheet's check
  boxes are read from the file and written back after, so a later `write_xlsx_cells` no longer
  saves a copy for them. A sheet with any other form control still goes to the guard's copy.
- Reading a workbook now ends by saying boxes to tick are real check boxes (the same note
  that points charts to the chart op); without it the agent never looked for the op.
- The Excel skill says when to use them and how to list what is ticked with plain formulas.

## Checked
- Tests: the boxes sit in the cells with text and link in order; they and their links survive
  a later formula write; empty ranges and a box linked to its own cell are refused.
- 082's checker on the task's own workbook with the op alone: 126 boxes, all in their cells,
  126 distinct link cells, 16 of its 40 points before any summary formula is written.
- LibreOffice 24.2 opens the file and draws the boxes.
- Live 082 runs (OpenCode deepseek flash, one each): with the op alone the agent did not find
  it and built a dropdown (0.375); with the read note it used the op for all 126 labels and
  scored 0.675 (before: 0.42 and 0.17).

## Not verified
- Excel on Windows: the parts follow what Excel writes, but no file was opened there. A
  script could check it in the Windows CI job by opening the file through Excel's COM API.

## Follow-ups
- Keep check boxes on a sheet that also has comments (openpyxl writes its own VML there).
