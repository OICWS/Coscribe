# Standalone CoScribe office MCP server (partly shipped)

A user can read office content from any compatible MCP client and cite its source.

## Shipped

- A separate `coscribe-mcp` package exposes `read_pdf` over local stdio and shares the
  PDFium reader with the desktop app. An explicit folder limits the file paths the tool accepts.
- Word, Excel, PowerPoint and text readers and directory discovery use the same shared
  root as the PDF tool. The package documents standalone installation and client configuration.
- Streamable HTTP accepts bearer credentials on loopback, with HTTPS reverse proxy
  instructions for remote deployments.
- Standalone wheel CI builds and installs the package on Linux and Windows. It calls the
  installed console command to find a sample document and read page 2 in isolation.

## Not verified

- A paid Claude model turn, dsh, WorkBuddy, or the native Windows desktop app.

## Follow-ups

- PyPI distribution and MCP Registry submission are tracked in #1275.

- Validate an office client and evaluate per-user authorization, uploads, and writes (#1261).
