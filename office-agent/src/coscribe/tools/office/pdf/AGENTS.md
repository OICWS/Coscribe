# tools.office.pdf: PDF read, write and modify tools

## Purpose
Owns the PDF tools of the app: `WritePdf`, which renders the shared markdown subset with
`reportlab` (fonts in `fonts.py`), and `EditPdf` (`edit.py`), which puts pages in, takes them out or
moves them with `pypdf`, keeps the file's properties, repairs ToUnicode maps that send CJK text to
radicals, and rewrites or copies a header or page number in the page's own font (`running_text.py`,
`running_fonts.py`). Page text and the CJK radical check come from the PDF engine, `coscribe_pdf`,
which Grep and `coscribe-mcp` read with too, so a reading change goes there. Does not own the
page-image conversion (`tools/pdf_pages.py`), Word, Excel or PowerPoint.

## Public interface
`ApprovedInsert`, `PdfToolkit`, `build_pdf_tools`, `pdf_page_texts`, `PDFIUM_LOCK` (the lock around pdfium, shared with `tools/pdf_pages.py`). The coordinator reaches them through `coscribe.tools.office.document_tools`.

## Depends on
`coscribe_pdf` (the engine), `coscribe.runtime`, `coscribe.tools._output_truncation`, `coscribe.tools._thumbnail`,
`coscribe.tools._file_locks`, `coscribe.tools._known_fields`, `coscribe.tools._pdfium`, `coscribe.tools._revisions`,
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
- `edit.arrange` is the one place that rebuilds the page tree, and `verified.py` plans with it too.
  What belongs to a page goes with it or stops the change: labels, bookmarks and the opening page
  (`navigation.py`), layers and whether they show (`layers.py`), and tags with their alternative
  text and reading order (`inserted_tags.py`). An inserted page keeps the label of its own document.
- A named link belongs to the document that defines the name. `navigation.py` points links of
  inserted pages at that document's pages, and refuses when that page is left out but the name exists here.
- pypdf writes an encrypted file open. The receipt says so in `not_kept` (0090).
- `copy_header` looks for a repeated top line on original pages and copies it only to
  pages inserted by this call. It uses the same content and resource copier as `running_text`.
- A label's words and number read on, on one line. A copy outside the target page is not drawn.
- `radicals.py`: a radical stays when the file also draws or spells out its ideograph.
- `running_text` changes only the label's own text-showing ops and the line starts that place
  them, and moves the line start back before text placed after it in the same text object; a digit a font subset lacks comes from another subset of the same font, never from a
  different font, and a page it cannot change is named in the report, not drawn over.

## Tests
`tests/test_documents_tool.py` (the PDF cases), `tests/test_verified_pdf_writers.py`,
`tests/test_pdf_edit.py`, `tests/test_pdf_xmp_properties.py`, `tests/test_pdf_insert_links.py`, `tests/test_pdf_tags.py`, `tests/test_pdf_page_forms.py`,
`tests/test_pdf_running_text.py`, `tests/test_pdf_page_operations.py`, `tests/web/test_scheduled_pdf.py`.

## Verify by hand
A written PDF with CJK text opened in a real PDF reader on Windows.

## Reviewed
2026-12-22 (Info/XMP property guard). 2026-12-23 (what goes with a page).
