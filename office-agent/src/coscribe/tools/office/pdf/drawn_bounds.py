"""Where a page's label is really drawn, measured by PDFium. Adding up widths, spacing and moves
says where the next character would go, not where the last one ends."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from ..._pdfium import PDFIUM_LOCK, page_characters
from .page_resources import value
from .running_fonts import _resources


def visible_box(page: Any) -> tuple[float, float, float, float]:
    """The left, bottom, right and top of what a reader shows of the page."""
    media = page.mediabox
    crop = page["/CropBox"] if "/CropBox" in page else media
    left, bottom = (max(float(media[i]), float(crop[i])) for i in (0, 1))
    right, top = (min(float(media[i]), float(crop[i])) for i in (2, 3))
    return left, bottom, right, top


def fits(block: list[Any], source: Any, target: Any) -> bool:
    """Whether what shows of the label `block` draws on `source` shows whole at the same place of
    `target`."""
    left, bottom, right, top = visible_box(source)
    low_x, low_y, high_x, high_y = visible_box(target)
    if low_x <= left and low_y <= bottom and right <= high_x and top <= high_y:
        return True
    for x0, y0, x1, y1 in _character_boxes(block, source):
        x0, y0, x1, y1 = max(x0, left), max(y0, bottom), min(x1, right), min(y1, top)
        shown = x0 < x1 and y0 < y1
        inside = low_x - 1 <= x0 and low_y - 1 <= y0 and x1 <= high_x + 1 and y1 <= high_y + 1
        if shown and not inside:
            return False
    return True


def _character_boxes(block: list[Any], page: Any) -> list[tuple[float, float, float, float]]:
    """The box of each character that `block` draws alone on an empty copy of `page`."""
    import pypdfium2 as pdfium
    from pypdf import PdfWriter
    from pypdf.generic import ContentStream, DictionaryObject, NameObject, RectangleObject

    writer = PdfWriter()
    alone = writer.add_blank_page(1, 1)
    alone.mediabox = RectangleObject([float(v) for v in page.mediabox])
    resources = _resources(page)
    alone[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject(kind): value(resources, kind).clone(writer)
            for kind in ("/Font", "/ExtGState")
            if kind in resources
        }
    )
    stream = ContentStream(None, writer)
    stream.operations = block
    alone.replace_contents(stream)
    data = BytesIO()
    writer.write(data)
    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(data.getvalue())
        try:
            text = document[0].get_textpage()
            return [text.get_charbox(i) for i, char in page_characters(text) if not char.isspace()]
        finally:
            document.close()
