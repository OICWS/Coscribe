# tools.office.pdf: PDF read, write and modify tools

## Purpose
Owns the PDF tools of the app. Page text and the CJK radical check come from the PDF engine,
`coscribe_pdf` (`office-agent/packages/coscribe-pdf/`), which Grep and the standalone `coscribe-mcp`
server read with too, so a reading change goes there, not here. This component owns the page
fonts used when
writing (`fonts.py`) and `WritePdf`, which renders the shared markdown subset with
`reportlab`, and `EditPdf` (`edit.py`), which puts pages in, takes them out or moves them with
`pypdf`, keeps the file's properties and repairs ToUnicode maps that send CJK text to radicals,
and its `running_text` and `copy_header` ops (`running_text.py`), which finds a header or page-number label in each
page's content stream, rewrites its number in the page's own font codes and copies it onto a page
that lacks it, reading the page's fonts through `running_fonts.py`. Does not own the page-image conversion (`tools/pdf_pages.py`), Word, Excel or
PowerPoint.

## Public interface
`ApprovedInsert`, `PdfToolkit`, `build_pdf_tools`, `pdf_page_texts`, `PDFIUM_LOCK` (the lock around pdfium, shared with `tools/pdf_pages.py`). Import them from `coscribe.tools.office.pdf`; the coordinator
reaches them through `coscribe.tools.office.document_tools`.

## Depends on
`coscribe_pdf` (the engine), `coscribe.runtime`, `coscribe.tools._output_truncation`, `coscribe.tools._thumbnail`,
`coscribe.tools._file_locks`, `coscribe.tools._revisions`,
`coscribe.tools.office.markdown_blocks`, `coscribe.tools.office.table_layout`,
`coscribe.tools.office.toolkit`, `coscribe.tools._document_commit`, `coscribe.tools._workspace`.

## Invariants
- `pypdfium2` is not thread-safe: the engine's reader and the renderers in
  `tools/pdf_pages.py` and `pptx` hold the same process-wide lock, `coscribe_pdf.PDFIUM_LOCK`.
- `reportlab` and `pypdf` are imported inside the method that needs them (startup time).
- `verified.py` checks staged `EditPdf` output against the input page plan and declared targets,
  including save-as. `WritePdf` binds a whole replacement to the rendered bytes. Both commit
  through `SingleFileCommit` and refuse stale revisions before publication.
- Document title and subject edits must agree with any existing corresponding XMP value.
  `xmp_properties.py` refuses a conflicting or unverifiable edit; the XMP packet is not rewritten.
- A page extraction also checks that revision and requires a separate copy. It reuses page
  deletion's form pruning, XFA refusal and navigation rules.
- For a tagged subset, `tags.py` checks page MCIDs against the parent tree, prunes dropped
  branches and verifies the reading order on the staged file. Unsupported mappings stop the edit.
- For one scheduled insertion, `ApprovedInsert` resolves files, renders the approved bytes and
  checks the same receipt and page count. `SingleFileCommit` owns publication and recovery (0074, 0076).
- A named link means something only in the document that defines the name. `navigation.py` points
  the links of inserted pages at their own document's pages, and refuses the insertion when that
  page is left out and the name belongs to another page here.
- pypdf writes an encrypted file open. The receipt says so in `not_kept` (0090).
- `copy_header` looks for a repeated top line on original pages and copies it only to
  pages inserted by this call. It uses the same content and resource copier as `running_text`.
- `running_text` changes only the label's own text-showing ops and the line starts that place
  them, and moves the line start back before text placed after it in the same text object; a digit a font subset lacks comes from another subset of the same font, never from a
  different font, and a page it cannot change is named in the report, not drawn over.

## Tests
`tests/test_documents_tool.py` (the PDF cases), `tests/test_verified_pdf_writers.py`,
`tests/test_pdf_edit.py`, `tests/test_pdf_xmp_properties.py`, `tests/test_pdf_insert_links.py`,
`tests/test_pdf_tags.py`, `tests/test_pdf_page_forms.py`,
`tests/test_pdf_running_text.py`, `tests/web/test_scheduled_pdf.py`.

## Verify by hand
A written PDF with CJK text opened in a real PDF reader on Windows.

## Reviewed
2026-11-30 (EditPdf added; running_text added). 2026-12-07 (SearchPdf merged into Grep).
2026-12-12 (approved insertion and recovery).
2026-12-19 (verified PDF writes). 2026-12-22 (Info/XMP property guard).
