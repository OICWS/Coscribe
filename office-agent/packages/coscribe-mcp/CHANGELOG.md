# Coscribe MCP changelog

## Unreleased

The DOCX Editing and XLSX Editing guides for Claude Code and Codex use
six new local stdio tools in a checkout build. The HTTP tool set is unchanged.

- `inspect_docx` — Read a .docx revision and exact paragraph text with body and table locations.
- `edit_docx` — Replace inspected text in a new .docx copy and verify the saved paragraphs.
- `inspect_docx_form` — Read a .docx revision and locate body form fields, check boxes and locks.
- `fill_docx_form` — Fill inspected Word form fields in a new .docx copy and verify the stored answers.
- `inspect_xlsx` — Read a .xlsx revision and locate typed input values and formats.
- `edit_xlsx` — Replace existing input values in a new .xlsx copy and verify dependent caches.

## 0.2.1 (2026-12-27)

**If you relied on a clean `check_edit` receipt from 0.2.0, run the check again.** 0.2.0
compared a list of known fields. It could report no collateral change although one of
these had changed or was gone:

- Excel: sheet and workbook protection, headers and footers, the date system, theme colors,
  document properties, pictures and shapes, partly formatted text in a cell, table styles,
  named styles, sheet order, gridline, zero and zoom settings, page breaks, printed gridlines,
  repeat print columns, sheet direction, watched cells, ignored errors, and the totals and
  kept rows of a PivotTable.
- Word: tracked-changes and every other document setting, theme, fonts, document properties,
  comments, footnotes, pictures, charts, embedded files and custom XML.
- PDF: attachments, actions that run when the file opens, tags, language, viewer settings, page
  transitions, encryption and permissions.
- PowerPoint: a link that was lost from a text or table cell named in `scope`.

0.2.1 compares the whole file and names each change. What it leaves out is save dates and
values that every save writes again.

### Also changed

`check_edit`:

- Two PDF spellings of one number, such as 595 and 595.0, are no longer a change.
- A Word bookmark that lost its start or its end is named.
- An exact Word text anchor can hold tabs and line breaks.
- An Excel style is compared by what it says, not by its number. Dates are compared below a
  millisecond, and a chart's number format and style are compared too.
- A PowerPoint file that spells the same links or layout another way is no longer a change.

`edit_deck`:

- Decks that other programs wrote can be edited. Many were refused as collateral changes.
- A small schema fault that the slide already had no longer stops an edit.
- A photo stored on its side is put in upright.

`build_deck` and `check_deck`:

- A deck built from pages uses its own title and text fonts as the PowerPoint theme fonts. They
  were always Calibri.
- Ring segments, gradients, crossed polygons and line breaks in table cells look as they do on the
  page, and a picture's alternative text is kept. A deck built again can change in these places.
- A table cell whose text is an object or a list is refused. Its source code was shown on the slide.
- A deck check warns when the lines of a text run out of its box or the card behind it.

`build_dashboard`:

- A failed export leaves no half-written file.
- A whole number too long for a page to show exactly is refused. Write it as text.

The tools and their arguments are the same. The five engines are pinned to 0.2.1.

## 0.2.0 (2026-12-21)

This first public release includes the work prepared for 0.1.0, which was never
published. `coscribe-mcp` pins `coscribe-dashboard`, `coscribe-pdf`, `coscribe-pptx`,
`coscribe-xlsx` and `coscribe-docx` to 0.2.0.

Local stdio offers all ten tools. Authenticated loopback HTTP offers file
listing, Excel and PDF reads and checks of presentations and Dashboard sources.
The [installation guide](README.md#install-and-configure) covers the server and
the optional PPTX Pages, PPTX Editing and Dashboard plugins.

| Tool | Purpose |
| --- | --- |
| `list_files` | List folders and the files Coscribe can read, one directory at a time. |
| `read_sheet` | List worksheets or read values, formulas and stored results from an XLSX range. |
| `read_pdf` | Extract selectable PDF text with 1-based physical page numbers. |
| `build_deck` (local stdio only) | Compile a pages directory of numbered SVG or HTML slides into an editable .pptx. |
| `check_edit` (local stdio only) | Compare two XLSX, PPTX, DOCX or PDF files against the declared edit without writing. |
| `check_deck` | Check an existing .pptx relative to the shared folder without modifying it. |
| `inspect_deck` (local stdio only) | List a presentation's revision, slide IDs, shape IDs and permitted edits. |
| `edit_deck` (local stdio only) | Apply inspected edits to a new .pptx copy without replacing any file. |
| `check_dashboard` | Check a Dashboard source page and its datasets without writing a file. |
| `build_dashboard` (local stdio only) | Check a Dashboard and export it as one offline HTML file. |

### Reading edit receipts

Both tools below return
[edit receipts](README.md#reading-edit-receipts) over local stdio only.

| `check_edit` | `edit_deck` |
| --- | --- |
| Reports `requested`, `allowed`, `collateral`, `unchanged` and `unverified` with both file hashes. | Checks planned edits before saving a new copy. Reports `requested` and `allowed_consequences` with empty `collateral` on success. Unexpected changes stop the save. |

A change at a `requested` target does not prove the new content is correct.
An `unverified` finding is not a pass, even with no `collateral` changes.
