# Coscribe's PDF engine as a package of its own, and a standalone MCP server over it (partly shipped)

Why: the maintainer's direction ships Coscribe's office engines as plugins for other agents
that share one engine with the app (#1261). Decision 0069 sets the shape: engines in
`office-agent/packages/`, the app using them from the checkout, MCP as a thin adapter.

## Shipped
- `coscribe-pdf` (`office-agent/packages/coscribe-pdf/`): page text via PDFium with physical
  page numbers, the CJK radical check and `readable`, and the process-wide PDFium lock. It needs
  only `pypdfium2`. The app's `ReadPdf`, `SearchPdf`, `EditPdf`, the grep over office formats
  and the deck checker read through it; `tools/office/pdf/text.py` is gone, and with it the
  import-linter exception for the deck checker importing the PDF format.
- `coscribe-mcp` (`office-agent/packages/coscribe-mcp/`): `list_files` and `read_pdf` over
  stdio or bearer-authenticated Streamable HTTP on loopback, scoped to one shared folder. Reads
  run off the event loop. Its README says what the app adds.
- Both are uv workspace members; `scripts/install_locked.py` installs the engines editable after
  the locked list. `lint-imports` keeps the engine free of the app and of transports, and keeps
  the app off the adapter.
- The `Standalone MCP wheel` workflow builds both wheels on Linux and Windows, calls the
  installed command over stdio and runs each package's tests against the wheels.

## Not verified
- A paid model turn in Claude Code, OpenCode, dsh or WorkBuddy, a deployed HTTPS proxy, and the
  native Windows desktop app (its sidecar now bundles `coscribe_pdf` through PyInstaller).

## Follow-ups
- PPTX Pages as the next engine (`docs/plan.md` item 6.1), in the same shape.
- PyPI and MCP Registry publication (#1275), after review.
- Per-user authorization, uploads and writable tools for remote use (#1261).
