# CoScribe PDF text as a standalone MCP tool (partly shipped)

A user can call a CoScribe office tool from an MCP client and cite each source page.

## Shipped

- A separate `coscribe-mcp` package exposes `read_pdf` over local stdio and shares the
  PDFium reader with the desktop app. An explicit folder limits the file paths the tool accepts.
- The result carries physical page numbers and reports truncated page text. The package has
  its own installation and client configuration instructions.

## Not verified

- A paid Claude model turn, dsh, WorkBuddy, or the native Windows desktop app.

## Follow-ups

- Validate an office client and evaluate authenticated remote access before expanding the tool
  list (#1261).
