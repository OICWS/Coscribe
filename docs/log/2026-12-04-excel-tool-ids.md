# The Excel tools take their Claude Code style ids (shipped)

Why: #1207 step 2, the Excel family after the file and Word tools (#1224, #1228); decision 0063.

## Shipped
- `read_xlsx` is `ReadSpreadsheet`, `write_xlsx_cells` `WriteCells`, `modify_xlsx`
  `EditSpreadsheet` and `recalc_xlsx` `RecalculateSpreadsheet`. Every old id is in `RENAMED`; the
  toolkit methods keep the old names. The kind rules read the original id (#1230), so none
  changed.
- The coordinator's prompt, the Excel, dashboard and pptx-pages skills and the tool docstrings
  name the new ids. `WriteCells`' first line now says "spreadsheet": the three other Excel tools
  carry the word in their names, and a search for "spreadsheet" otherwise dropped it below the
  cut (`tests/test_tool_search_recall.py`).

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- The PowerPoint, PDF and remaining families, in `docs/plan.md`.
