# tools.office.pdf: PDF read, search, write and modify tools

## Purpose
Owns reading and searching a PDF's text. `text.py` uses the reader shared with the standalone
`coscribe_mcp.pdf` package. This component also owns the page fonts used when
writing (`fonts.py`) and `WritePdf`, which renders the shared markdown subset with
`reportlab`, and `EditPdf` (`edit.py`), which puts pages in, takes them out or moves them with
`pypdf`, keeps the file's properties and repairs ToUnicode maps that send CJK text to radicals,
and its `running_text` op (`running_text.py`), which finds a header or page-number label in each
page's content stream, rewrites its number in the page's own font codes and copies it onto a page
that lacks it, reading the page's fonts through `running_fonts.py`. Does not own the page-image conversion (`tools/pdf_pages.py`), Word, Excel or
PowerPoint.

## Public interface
`PdfToolkit`, `build_pdf_tools`, `pdf_page_texts`, `PDFIUM_LOCK` (the lock around pdfium, shared with `tools/pdf_pages.py`). Import them from `coscribe.tools.office.pdf`; the coordinator
reaches them through `coscribe.tools.office.document_tools`.

## Depends on
`coscribe.runtime`, `coscribe.tools._output_truncation`, `coscribe.tools._thumbnail`,
`coscribe.tools.files`, `coscribe.tools.office.markdown_blocks`, `coscribe.tools.office.table_layout`,
`coscribe.tools.office.toolkit`.

## Invariants
- `pypdfium2` is not thread-safe: the shared reader and the renderers in
  `tools/pdf_pages.py` and `pptx` use the same process-wide lock.
- `reportlab` and `pypdf` are imported inside the method that needs them (startup time).
- `EditPdf` writes to a temporary file next to the target and replaces it only when every op
  succeeded, so a refused op leaves the file as it was.
- `running_text` changes only the label's own text-showing ops and the line starts that place
  them, and moves the line start back before text placed after it in the same text object; a digit a font subset lacks comes from another subset of the same font, never from a
  different font, and a page it cannot change is named in the report, not drawn over.

## Tests
`tests/test_documents_tool.py` (the PDF cases), `tests/test_pdf_edit.py`,
`tests/test_pdf_running_text.py`.

## Verify by hand
A written PDF with CJK text opened in a real PDF reader on Windows.

## Reviewed
2026-11-30 (EditPdf added; running_text added).
