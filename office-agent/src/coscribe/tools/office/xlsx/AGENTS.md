# tools.office.xlsx: Excel (.xlsx) read, write and modify tools

## Purpose
The host owns worksheet reads (`read_view.py`), command parsing (`blocks.py`,
`csv_blocks.py`), layout, objects, controls, findings, save guards and publication.
`coscribe-xlsx` owns cell and block types, patching, style and chart caches,
IronCalc evaluation and dependencies, number formatting, comparison and input copies.
The host keeps rebuild recovery in `original.py` and full recalculation in `calc.py`.

## Public interface
`SpreadsheetToolkit` (including `drafts` for chat-scoped WriteCells conflicts), `build_spreadsheet_tools`, `decode_csv`, the text of a CSV file in UTF-8 or GB18030, `displayed_text`, the one reading of number formats, `sheet_default_width`, and `workbook_findings`, a finished workbook's findings by cell for CheckDocument (computed on a copy). `inspect_xlsx` and `edit_xlsx_copy` bind the library copy API to workspace grants.
Import them from `coscribe.tools.office.xlsx`.

## Depends on
`coscribe.runtime`, `coscribe.thread_paths`, `coscribe.tools._document_commit`, `coscribe.tools._file_locks`, `coscribe.tools._known_fields`, `coscribe.tools._output_truncation`,
`coscribe.tools._revisions`, `coscribe.tools._table_row`, `coscribe.tools._workspace`.

## Invariants
- Open a workbook with `open_workbook` (`coscribe_xlsx`), never `openpyxl.load_workbook`, which loses texts and print settings.
- Use engine-neutral blocks (0011) and compute and save formula values in-process (0012).
- The library copy path reserves source and output, binds original values and a revision,
  and publishes exclusively after independent formula and chart checks. It never rebuilds.
- `guard.py` runs before registered tools save an existing workbook. For cell-only writes it can
  carry self-contained sparkline groups into the guarded copy. Keep the original untouched
  and distinguish `retained_in_copy` from `lost_if_saved_over_original`. Structural edits
  can invalidate the sparkline ranges and do not use this path.
- Finish recalculation and chart caches on the stage. Compare fields against the bound
  edit before publishing an existing XLSX through `SingleFileCommit` (0084).
  Keep the requested changes and allowed consequences separate in the receipt.
- What the save drops without a field of its own goes to a copy, or is named in `not_kept` when
  it is only a printer, program or note-display setting (0090).
- New values, formulas, looks, cells and sheets are patched into the file (`patch.py`, 0091, 0094,
  0097), and so are charts and the settings of a sheet (`object_patch.py`, 0098). Every other part
  keeps its bytes. What cannot be settled raises `Unsupported`. Registered tools may use the guarded rebuild. A new
  operation of `EditSpreadsheet` is carried out in `engine_objects.py` first, and is patched only
  where it can change no formula result. `affected.py` may name a formula too many, never one too
  few, except for an add-in or a macro, whose kept result `recalc.unchanged` lists. A test of the
  rebuild uses the `workbook_rebuild` fixture.
- A locked structure refuses a new, renamed or deleted sheet (`refuse_locked_structure`).
- A structure operation takes every reference along or is refused with the places named (0095):
  sheets in `sheet_names.py`, table headings in `table_headings.py`, texts that INDIRECT and
  HYPERLINK read in `text_addresses.py`, which refuses an address that a formula builds. Add a new
  way to name a sheet there, not in one operation.
- What openpyxl changes in content nobody named is put back in `original.py`, for every operation
  (`tests/test_xlsx_untouched_content.py`).

## Tests
`tests/test_xlsx_patch.py`, `tests/test_xlsx_object_patch.py`,
`tests/test_xlsx_untouched_content.py`, `tests/test_xlsx_structure.py`,
`tests/test_verified_xlsx.py`, `tests/test_xlsx_edit_copy.py`, `tests/test_office_revision_checks.py`,
`tests/test_spreadsheets_tool.py`, `tests/test_xlsx_blocks.py`, `tests/test_xlsx_calc.py`,
`tests/test_xlsx_column_widths.py`, `tests/test_evals_xlsx.py`.

## Verify by hand
A written workbook with formulas, charts and conditional formats opened in real Excel on Windows.

## Reviewed
2026-12-27 (shared input edits).
