from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from ....runtime import tool_metadata
from ..._output_truncation import cap_read_output
from .toolkit import PdfToolkit

# Asked to re-lay out a contract given as a PDF, the model rebuilt it in Word and handed back
# only the .docx, offering a PDF "if you want"; the person gave a PDF and checks the PDF.
# Reading the file is when it hears which format the result must be.
_FORMAT_NOTE = (
    "\n\nWhen the person asks you to change this PDF, what they get back is a PDF: if you "
    "rebuild it in Word or another format, export that to PDF and give them the PDF. "
    "EditPdf puts pages in (a new page made as its own PDF), takes them out or moves them, "
    "and keeps the file's properties."
)


def build_pdf_tools(toolkit: PdfToolkit) -> list[Callable[..., Any]]:
    """The PDF tools, bound to `toolkit`."""

    def read_pdf(path: str, start_page: int = 1, end_page: int = 0) -> str:
        """Extract the text contents of a PDF file under the workspace, page by page.

        For a long PDF, find the relevant pages with `SearchPdf` first and
        read only that range, rather than the whole document.

        Args:
            path: file to read, relative to the workspace root
            start_page: first page to read (1-based)
            end_page: last page to read, inclusive; 0 means through the last page
        """
        return (
            cap_read_output(
                toolkit.read_pdf(path=path, start_page=start_page, end_page=end_page),
                "read fewer pages at a time with start_page and end_page, or use SearchPdf",
            )
            + _FORMAT_NOTE
        )

    def write_pdf(path: str, content: str, overwrite: bool = True) -> dict[str, object]:
        """Create a PDF file under the workspace from structured text.

        Uses the same markdown subset as `WriteDocument` (headings, bullets,
        numbered items, pipe tables, and plain paragraphs).

        The response's `preview_path` (when the file can be drawn) names
        a rendered thumbnail of the first page the user can see in the
        chat UI -- not something to fetch or parse yourself.

        Args:
            path: file to write, relative to the workspace root
            content: document content in the markdown subset described above
            overwrite: whether to replace the file if it already exists
        """
        return toolkit.write_pdf(path=path, content=content, overwrite=overwrite)

    def modify_pdf(path: str, ops: list[dict[str, Any]], save_as: str = "") -> dict[str, object]:
        """Change a PDF that already exists: put in pages from another PDF, delete or move pages,
        set its document properties, renumber its page labels. Its other pages, properties and
        bookmarks stay as they were. Build a new page (a table of contents, a cover) as its own
        PDF first, then insert it; a contents page goes after the cover ("at": 2), and its entries
        give the page numbers the pages will have once it is in.

        Ops, applied in order; page numbers are 1-based and count the pages as they are at
        that op:
          {"op": "insert", "from": "toc.pdf", "pages": "1", "at": 2}  -- "pages" of "from"
              ("" for all) so the first of them becomes page "at"
          {"op": "delete", "pages": "3,5-7"}
          {"op": "move", "pages": "5", "to": 2}
          {"op": "properties", "title": "...", "author": "...", "subject": "...", "keywords": "..."}
          {"op": "running_text", "text": "Page {n}", "first": 1, "pages": ""}  -- a line every
              page draws, such as a header or the page-number label as the file spells it
              ("第 {n} 页"): a page without it (one put in) gets the nearest page's copy, same
              place, font and colour, and {n} becomes each page's number (page 1 shows
              "first"). Runs after the page changes.
        When pages go in, out or move and the pages draw their own numbers, those numbers are
        set to where the pages now are, and a page put in gets the label too; "renumber": false
        on the insert, delete or move keeps the old numbers, only when the person asked for that.

        Saving also repairs Chinese text that a PDF maker mapped to radicals (⽬ for 目), so the
        text copies and searches as it reads.

        Args:
            path: the PDF to change, relative to the workspace root
            ops: the changes, in order
            save_as: another file to save to; empty saves over `path`
        """
        return toolkit.modify_pdf(path=path, ops=ops, save_as=save_as)

    def search_pdf(
        query: str, path: str = ".", pattern: str = "*.pdf", regex: bool = False
    ) -> list[dict[str, object]]:
        """Search PDF files under the workspace line by line, returning each
        matching line with its page number (at most 100 matches).

        Finds matches without needing to ReadPdf an entire (possibly large)
        document into context first.

        Args:
            query: substring to search for, or a Python regular expression when regex is true
            path: a PDF file, or a directory to search under, relative to the workspace root
            pattern: glob pattern to filter PDF files by when path is a directory
            regex: treat query as a regular expression instead of a literal substring
        """
        return toolkit.search_pdf(query=query, path=path, pattern=pattern, regex=regex)

    def _pdf(func: Callable[..., Any], name: str, risk: Literal["READ", "WRITE_LOCAL"]) -> Any:
        return tool_metadata(func, name=name, risk_category=risk, category="documents")

    return [
        _pdf(read_pdf, "ReadPdf", "READ"),
        _pdf(write_pdf, "WritePdf", "WRITE_LOCAL"),
        _pdf(modify_pdf, "EditPdf", "WRITE_LOCAL"),
        _pdf(search_pdf, "SearchPdf", "READ"),
    ]
