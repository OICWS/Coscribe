# Coscribe MCP changelog

## 0.1.0 (unreleased)

The first standalone adapter pins `coscribe-dashboard`, `coscribe-pdf` and `coscribe-pptx`
to 0.1.0. Local stdio includes all six tools. Authenticated loopback HTTP supports
listing, PDF reads and checks of presentations and Dashboard sources.

| Tool | Purpose |
| --- | --- |
| `list_files` | List folders and the files Coscribe can read, one directory at a time. |
| `read_pdf` | Extract selectable PDF text with 1-based physical page numbers. |
| `build_deck` (local stdio only) | Compile a pages directory of numbered SVG or HTML slides into an editable .pptx. |
| `check_deck` | Check an existing .pptx relative to the shared folder without modifying it. |
| `check_dashboard` | Check a Dashboard source page and its datasets without writing a file. |
| `build_dashboard` (local stdio only) | Check a Dashboard and export it as one offline HTML file. |
