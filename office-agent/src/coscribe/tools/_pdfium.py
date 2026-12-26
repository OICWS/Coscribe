"""The one lock around PDFium, which lives in the PDF engine so the app's renderers and its PDF
reader (and any other package in the same process) share it: see `coscribe_pdf._lock` for why."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from coscribe_pdf import PDFIUM_LOCK

if TYPE_CHECKING:
    from pypdfium2 import PdfDocument

__all__ = ["PDFIUM_LOCK", "init_static_forms", "page_characters"]


def init_static_forms(document: PdfDocument) -> None:
    """Enable drawing existing AcroForm widgets before loading a page. No XFA or JS callbacks."""
    import pypdfium2.raw as pdfium_c

    if document.get_formtype() == pdfium_c.FORMTYPE_ACRO_FORM:
        document.init_forms(config=pdfium_c.FPDF_FORMFILLINFO(version=2, xfa_disabled=True))


def page_characters(textpage: Any) -> Iterator[tuple[int, str]]:
    """Each character with the index PDFium knows it by. Its text can't be counted instead: PDFium
    gives an emoji two indexes, and leaves a glyph without a character out of the text."""
    import pypdfium2.raw as pdfium_c

    high = 0
    for index in range(textpage.count_chars()):
        code = pdfium_c.FPDFText_GetUnicode(textpage, index)
        if 0xD800 <= code < 0xDC00:
            high = code
            continue
        if 0xDC00 <= code < 0xE000:
            code = 0x10000 + ((high - 0xD800) << 10) + (code - 0xDC00) if high else 0
        high = 0
        if code:
            yield index, chr(code)
