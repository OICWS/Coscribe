# Standalone CoScribe office MCP server (partly shipped)

A user can read office content from any compatible MCP client and cite its source.

## Shipped

- A separate `coscribe-mcp` package exposes `read_pdf` over local stdio and shares the
  PDFium reader with the desktop app. An explicit folder limits the file paths the tool accepts.
- Word, Excel, PowerPoint and text readers and directory discovery use the same shared
  root as the PDF tool. The package documents standalone installation and client configuration.
- Streamable HTTP accepts bearer credentials on loopback, with HTTPS reverse proxy
  instructions for remote deployments.

## Not verified

- A paid Claude model turn, dsh, WorkBuddy, or the native Windows desktop app.

## Follow-ups

- Validate an office client and evaluate per-user authorization, uploads, and writes (#1261).
