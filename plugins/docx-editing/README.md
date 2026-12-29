# DOCX Editing

Use this guide in Claude Code or Codex to change a paragraph or table
cell, fill a native Word form or tick check boxes. Coscribe creates and
verifies a separate file. Your host can receive inspected text and answers.

## Set up

1. [Build the six local packages and configure Coscribe MCP](../../office-agent/packages/coscribe-mcp/README.md#install-and-configure)
   from this checkout. Use the checkout install command with `--reinstall`.
   An older engine can share the same version and lack the Word tools.
   Point the local stdio server at a dedicated project folder that supports
   hard links.
2. Add this repository as a marketplace and install the guide in your client.

   **Claude Code**

   ```sh
   claude plugin marketplace add /path/to/Coscribe
   claude plugin install docx-editing@coscribe
   ```

   **Codex**

   ```sh
   codex plugin marketplace add /path/to/Coscribe
   codex plugin add docx-editing@coscribe
   ```

3. Check that the connected server lists `inspect_docx` and `edit_docx`.
   Ask for a change such as “In report.docx, change April to May in the
   first table’s Delivery cell. Keep the heading as April. Save a fresh
   report-may.docx and check both locations.”

4. For a form, check for `inspect_docx_form` and `fill_docx_form`. Try “In
   registration.docx, check Contact, change Applicant from Lee to Ada and
   leave Approved by alone. Save registration-ada.docx and check the form.”
   Locked fields are identified by name. Use inspection to distinguish
   repeated names and confirm the original answer, including a check box's
   current state.

The guide grants no access. A refusal leaves the original intact. Never
remove protection or rebuild the document to work around a refusal.

## Marketplace layout

Claude Code and Agent Plugins 1.1.0 clients start in this folder. Codex
CLI 0.180.0 rejects its root manifest before reading the client manifest.
The Codex marketplace entry starts in `skills/` and selects
`./docx-editing`. Both clients install the same [guide](skills/docx-editing/SKILL.md).
