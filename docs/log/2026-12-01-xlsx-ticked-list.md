# The checkboxes op lists what is ticked beside the table (shipped)

Why: OfficeVal dev task 082 asks for a box beside each of 126 labels (two label columns, a
merged group column) and the ticked ones listed on the right. The skill's list formula covered
one label column, so the agent copied the labels into helper columns and listed the copies; the
grader wants the list to read the labels, and a copy goes stale when a label is edited.

## Shipped
- `modify_xlsx`'s `checkboxes` op takes `"list": "I5"`, and `"list_with": "A"` for a group
  column: from that cell down, formulas name each ticked item in box order and close up when a
  box is cleared (`tools/office/xlsx/ticked_list.py`). Beside each link cell go a running count
  and the box's row and column in the labelled block; the list is `INDEX` of the labels
  themselves at those positions, no array formula. A merged group is read from its top cell.
  The link column and those beside it are hidden when they hold nothing else; a list that would
  run into them, or write over a cell that holds something, is refused.
- CHOOSE over every label was tried first: Excel and IronCalc take it, LibreOffice answers
  Err:508 with 126 arguments, so the agent saw errors in its PDF check and rebuilt the list.
- The Excel skill points at `list` instead of the hand-written formulas.
- 082 on Flash: 0.5 before; 0.875 and 0.8 with the final version (two runs). The points still
  missed are the grader reading the hidden count column next to the list as part of it.

## Not verified
- The list in the real Excel on Windows; checked with IronCalc and LibreOffice.
