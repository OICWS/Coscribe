# tools.office.xlsx: Excel (.xlsx) read, write and modify tools

## Purpose
Owns the spreadsheet tools: reading each sheet with its layout, writing engine-neutral blocks
of cells (`blocks.py`, `csv_blocks.py`) through openpyxl (`engine_openpyxl.py`,
`engine_objects.py`, with `chart_labels.py` for named data labels and pie connector lines), column widths and layout, the guard that stops a user's workbook losing
content (`guard.py`, `scope.py`, `chart_values.py`, with field comparison in `coscribe-xlsx`), check boxes written and kept as parts openpyxl cannot hold (`form_controls.py`) with the list of what is ticked (`ticked_list.py`), the findings checks (`findings.py`) and formula recalculation with IronCalc
(`calc.py`, with cache dependency checks in `precedents.py`), and patching plain values into the file (`patch.py`, with the formulas they reach in `affected.py`). `chat_chart.py` snapshots worksheet ranges for charts in chat. Does not own Word, PDF
or PowerPoint, or how the viewer draws a workbook.

## Public interface
`SpreadsheetToolkit` (including `drafts` for chat-scoped WriteCells conflicts), `build_spreadsheet_tools`, `displayed_text` for common numeric formats, and `workbook_findings`, a finished workbook's findings by cell for CheckDocument (computed on a copy). Import them from `coscribe.tools.office.xlsx`.

## Depends on
`coscribe.runtime`, `coscribe.thread_paths`, `coscribe.tools._document_commit`, `coscribe.tools._file_locks`, `coscribe.tools._output_truncation`,
`coscribe.tools._revisions`, `coscribe.tools._workspace`.

## Invariants
- A workbook is written as engine-neutral blocks, not engine calls
  (`docs/decisions/0011-workbooks-are-written-as-engine-neutral-blocks.md`).
- Formula values are computed in-process and written into the file; no spreadsheet application
  is required (`docs/decisions/0012-the-product-does-not-depend-on-libreoffice.md`).
- `guard.py` runs before every save of an existing workbook. For cell-only writes it can
  carry self-contained sparkline groups into the guarded copy. Keep the original untouched
  and distinguish `retained_in_copy` from `lost_if_saved_over_original`. Structural edits
  can invalidate the sparkline ranges and do not use this path.

- Finish recalculation and chart caches on the stage. Compare fields against the bound
  edit before publishing an existing XLSX through `SingleFileCommit` (0084).
  Keep the requested changes and allowed consequences separate in the receipt.
- What the save drops without a field of its own goes to a copy, or is named in `not_kept` when
  it is only a printer, program or note-display setting (0090).
- New plain values for existing cells are patched into the file, and every other part keeps its
  bytes (`patch.py`, 0091). What it cannot settle raises `Unsupported` and goes to the rebuild.
  `affected.py` may name a formula too many, never one too few, except for an add-in or a
  macro, whose kept result `recalc.unchanged` lists. A test of the rebuild with a
  plain value uses the `workbook_rebuild` fixture.

## Tests
`tests/test_xlsx_patch.py`,
`tests/test_verified_xlsx.py`,
`tests/test_office_revision_checks.py`,
`tests/test_spreadsheets_tool.py`, `tests/test_xlsx_blocks.py`, `tests/test_xlsx_calc.py`,
`tests/test_xlsx_column_widths.py`, `tests/test_evals_xlsx.py`.

## Verify by hand
A written workbook with formulas, charts and conditional formats opened in the real Excel on
Windows.

## Reviewed
2026-10-17 (first card).
