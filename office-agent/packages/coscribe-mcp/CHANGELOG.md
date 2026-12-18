# Coscribe MCP changelog

## 0.2.0 (unreleased)

- New tool `check_edit` — Compare two XLSX, PPTX or DOCX files against the declared edit without writing.

The new tool and the existing PowerPoint writer both return
[edit receipts](README.md#reading-edit-receipts) over local stdio only.

| `check_edit` | `edit_deck` |
| --- | --- |
| Reports `requested`, `allowed`, `collateral`, `unchanged` and `unverified` with both file hashes. | Checks planned edits before saving a new copy. Reports `requested` and `allowed_consequences` with empty `collateral` on success. Unexpected changes stop the save. |

A change at a `requested` target does not prove the new content is correct.
An `unverified` finding is not a pass, even with no `collateral` changes.

## 0.1.0 (unreleased)

The first standalone adapter pins `coscribe-dashboard`, `coscribe-pdf` and `coscribe-pptx`
to 0.1.0. Local stdio includes all eight tools. Authenticated loopback HTTP supports
listing, PDF reads and checks of presentations and Dashboard sources.

The `coscribe-mcp==0.1.0` package provides the tools. The optional PPTX Pages, PPTX Editing
and Dashboard plugins provide instructions for Claude Code and Codex. PPTX Editing
inspects an existing presentation and saves changes to a new copy. The
[installation guide](README.md#install-and-configure) covers both the server and plugins.

| Tool | Purpose |
| --- | --- |
| `list_files` | List folders and the files Coscribe can read, one directory at a time. |
| `read_pdf` | Extract selectable PDF text with 1-based physical page numbers. |
| `build_deck` (local stdio only) | Compile a pages directory of numbered SVG or HTML slides into an editable .pptx. |
| `check_deck` | Check an existing .pptx relative to the shared folder without modifying it. |
| `inspect_deck` (local stdio only) | List a presentation's revision, slide IDs, shape IDs and permitted edits. |
| `edit_deck` (local stdio only) | Apply inspected edits to a new .pptx copy without replacing any file. |
| `check_dashboard` | Check a Dashboard source page and its datasets without writing a file. |
| `build_dashboard` (local stdio only) | Check a Dashboard and export it as one offline HTML file. |
