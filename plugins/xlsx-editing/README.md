# XLSX Editing

Change existing Excel input cells from Claude Code or Codex. Coscribe checks
the saved values and related formula and chart caches before creating a
new workbook. A workbook it cannot verify stays untouched.

## Set up

1. [Build and install all six local wheels](../../office-agent/packages/coscribe-mcp/README.md#install-and-configure)
   from this checkout with `--reinstall`. The published 0.2.1 packages lack
   the editing tools. Connect the local stdio server to a dedicated project
   folder that supports hard links. The host can receive inspected cells.
2. Add the checkout as a marketplace and install this guide.

   **Claude Code**

   ```sh
   claude plugin marketplace add /path/to/Coscribe
   claude plugin install xlsx-editing@coscribe
   ```

   **Codex**

   ```sh
   codex plugin marketplace add /path/to/Coscribe
   codex plugin add xlsx-editing@coscribe
   ```

3. Check that the connected server lists `inspect_xlsx` and `edit_xlsx`.
   Try “In budget.xlsx, change the East region’s Units on the Sales sheet
   from 10 to 11. Leave West at 10. Save budget-east.xlsx and check both
   rows and the new total.”

The guide grants no access. The [engine](../../office-agent/packages/coscribe-xlsx/README.md)
edits existing input values only. A stale file, protected sheet, ambiguous
target or unsupported formula stops the whole change. Keep the original.

## Marketplace layout

Claude Code and Agent Plugins 1.1.0 clients use this folder. Codex CLI
0.180.0 rejects the 1.1.0 root manifest before reading its client manifest.
Use the Codex marketplace command above. Its entry starts in `skills/` and
selects `./xlsx-editing`. Both clients install the same [guide](skills/xlsx-editing/SKILL.md).
