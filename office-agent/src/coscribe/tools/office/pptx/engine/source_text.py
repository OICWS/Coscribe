"""Read source documents in the app for the deck checker's number comparison."""

from pathlib import Path

from pptx import Presentation


def source_text(path: Path) -> str:
    """The text of a file the deck is made from, for the number check."""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        from docx import Document

        document = Document(str(path))
        cells = (c.text for t in document.tables for row in t.rows for c in row.cells)
        return "\n".join([*(p.text for p in document.paragraphs), *cells])
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(str(path), data_only=True, read_only=True)
        values = (v for sheet in book for row in sheet.iter_rows(values_only=True) for v in row)
        return "\n".join(str(v) for v in values if v is not None)
    if suffix == ".pptx":
        from ..reading import render_slide

        # A chart's numbers are in its own data, not in the slide's text runs.
        deck = Presentation(str(path))
        return "\n".join(render_slide(slide, with_heading=True) for slide in deck.slides)
    if suffix == ".pdf":
        from coscribe_pdf import page_texts

        return "\n".join(text for _page, text in page_texts(path))
    return path.read_text(encoding="utf-8", errors="replace")
