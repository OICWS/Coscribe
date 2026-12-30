---
name: Excel Spreadsheets
description: How to build or change an Excel workbook with WriteCells and EditSpreadsheet - layout, formulas, styles, charts, and checking the result. Load before writing a workbook.
---
## Choose the work

- For **edits to an existing workbook**, including a new summary sheet, follow the short
  procedure below. The input workbook is the template. Preserve unrelated cells and objects.
- For a **new workbook, chart, financial model or report design**, first read
  `ReadSkillFile(name="Excel Spreadsheets", path="authoring.md")`. Use a native Excel chart
  for the workbook and ShowSpreadsheetChart for a chart in chat.
- For large or messy data, use a script for analysis if needed, then write formulas with
  WriteCells. Never replace formulas with calculated constants.

## Edit an existing table

If Read only lists sheets, read the needed cells with `Read(path, sheet, cell_range)`
(up to 1,000 cells per call). Saved formula results may be unverified or missing.
With the rows and available Layout from Read, **call WriteCells next**. For a simple edit the
remaining calls are WriteCells, CheckDocument, SendUserFile. Use these signatures
directly for deferred tools, e.g.
`UseTool(name="WriteCells", arguments={"path": ..., "blocks": [...]})`.

1. **WriteCells(path, blocks)** once, with all requested edits in one array. Use exact
   sheet names. Missing sheets are created. For example, to add a calculated column and
   a total, use these blocks together.

   ```json
   [
     {"sheet":"Order","at":"E1","rows":[["Cost"]],"like":"D1"},
     {"sheet":"Order","at":"E2","rows":[["=C2*D2"]],"like":"D2","fill_down_to":40},
     {"sheet":"Order","at":"D41","rows":[["Total","=SUM(E2:E40)"]],"like_row":40}
   ]
   ```

   - `like` copies the cell's style including its number format. Pick a cell of the same
     kind. `like_row` copies the style of each column in that row. Use these block fields
     to match the table without inspecting XML or scripting the styles. A new column
     styled like its left neighbour also fits to that column's width, up to the fit limit.
   - For a summary, include labels, formulas and totals together. Use
     `"style":{"bold":true}` on a header or totals block. Use `like_row` for the total
     so its label stays text and its numbers keep their formats. Skip decorative borders.
     Use a flat list with one style per position, e.g. `"col_styles":[null,{"num":"0.00"}]`.
     Use `"s"` inside a cell object only. Never nest cell maps in row_styles or col_styles.
   - Write linked formulas from source ranges. Use `overwrite: true` only when replacing
     a value you have read and the user wants changed. The writer fits columns automatically.
     Leave other formatting, widths, print settings and frozen panes alone.
2. **Only for requested objects or rules**, use EditSpreadsheet(path, ops) once.
   For a dropdown, pass e.g. `[{"op":"validation","sheet":"Order","range":"B2:B40","list":["Yes","No"],"message":"Choose Yes or No"}]`.
3. **CheckDocument(path)** once on the result. When deferred, call
   `UseTool(name="CheckDocument", arguments={"path":"orders.xlsx"})` with the returned path.
4. **SendUserFile(paths)** as soon as the check is clean. Send just the finished file
   (e.g. `paths=["orders.xlsx"]`) and give a brief answer.

## Refresh an existing PivotTable

For a one-time refresh, preserve the original `refreshOnLoad` and `fullCalcOnLoad`
settings, including omitted attributes. Check the saved cache records, filtered totals
and dependent formulas. Recalculating worksheet formulas alone cannot refresh a
PivotTable. Keep each report's hidden members and shared cache bindings intact.

## What verifies the edit

For an existing XLSX, check the returned `receipt`. Its `requested` list names the actual
changes and `allowed_consequences` lists derived updates such as chart caches. Check
`new_errors` for formulas that now show an error. If the tool refuses a collateral change
or an unverified value, the original is intact. Explain the named problem before trying a
different edit. For unverified cells, avoid quoting stale totals or predicting results.

A successful write has already saved and checked the workbook. Cells in `recalc.unchanged`
keep the original cached result because the formula and its inputs stayed the same.
Do not describe those results as freshly calculated. Compare `formula_results`
with the inputs. Review `recalc`, `findings` and `saved_layout` (including the saved header
and final row label). Fix concrete errors before delivery, but leave `older_problems`, which
the workbook had before the edit, unless the user asked for them. Report checks that did not run.
Skip extra reads, scripts, scratch copies, cosmetic passes and separate recalculation.

On `saved_as_copy` deliver that copy and leave the original untouched. A feature listed in
`retained_in_copy` was put back into the copy and needs no manual repair. Tell the user
where the copy is and what, if anything, is missing (`lost_in_copy` when provided,
otherwise `lost_if_saved_over_original`). When a receipt has `not_kept`, name those settings too.
