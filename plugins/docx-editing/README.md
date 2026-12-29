# DOCX Editing

Use this guide in Claude Code or Codex to update text in an existing Word
paragraph or table cell. Coscribe creates and verifies a separate file.
Your host can receive the inspected text.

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

The guide grants no access. A refusal leaves the original intact. Never
remove protection or rebuild the document to work around a refusal.
