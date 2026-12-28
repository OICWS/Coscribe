---
name: xlsx-editing
description: Change existing input values in an Excel .xlsx, keep its formulas and structure, and verify a new copy with Coscribe MCP.
---

Use the local Coscribe MCP server over stdio. Read the live descriptions of
`inspect_xlsx` and `edit_xlsx`. If either is missing, ask the user to connect
a server offering both in the intended project folder. This guide grants no
access. The host model can receive the returned cells.

1. Find the workbook with `list_files`. Use `inspect_xlsx` to list sheets,
   then inspect a small range with the row labels and column headings.
   Confirm the sheet, address, value, type and number format. If several
   locations fit, ask which to change. Keep one revision across inspections.
2. If any requested cell has a reason, explain it and stop.
   Pass the inspected revision, exact sheet, A1 address and unchanged typed
   value as `old_value` to `edit_xlsx`. Use one operation per cell and a fresh
   output name. Keep identifiers like "001" as text. A string beginning with
   `=` is literal text. Use null only for an intentional clear.
3. If the original changed, inspect it again and confirm every target before
   retrying. If the engine cannot verify a formula or chart cache, explain
   the refusal. Never remove protection, rebuild the workbook, replace
   formulas with values or write in place to bypass a refusal.
4. Inspect the saved copy. Match its revision and read back the intended
   values and types. Check the receipt for the requested cells and derived
   changes. Use `check_edit` with the original and copy and one `value` field
   per requested cell for a separate comparison. Match both hashes. Flag
   unexpected changes and any unverified results. Neither `check_edit` nor
   `read_sheet` recalculates formulas. Report the path, changes and checks.
