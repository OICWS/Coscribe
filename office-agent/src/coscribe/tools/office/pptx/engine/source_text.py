"""Read source documents in the app for the deck checker's number comparison."""

from pathlib import Path

from pptx import Presentation


def source_text(path: Path) -> str:
    """The text of a file the deck is made from, for the number check."""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        from coscribe_docx import blocks, body_of, texts

        return "\n".join(text.text for text in texts(blocks(body_of(path.read_bytes()))))
    if suffix == ".xlsx":
        from coscribe_xlsx import open_workbook, value_text

        book = open_workbook(str(path), data_only=True, read_only=True)
        values = (
            v for sheet in book.worksheets for row in sheet.iter_rows(values_only=True) for v in row
        )
        return "\n".join(value_text(v) for v in values if v is not None)
    if suffix == ".pptx":
        from ..reading import render_slide

        # A chart's numbers are in its own data, not in the slide's text runs.
        deck = Presentation(str(path))
        return "\n".join(render_slide(slide, with_heading=True) for slide in deck.slides)
    if suffix == ".pdf":
        from coscribe_pdf import page_texts

        return "\n".join(text for _page, text in page_texts(path))
    return path.read_text(encoding="utf-8", errors="replace")
