"""The one lock around PDFium, which lives in the PDF engine so the app's renderers and its PDF
reader (and any other package in the same process) share it: see `coscribe_pdf._lock` for why."""

from __future__ import annotations

from typing import TYPE_CHECKING

from coscribe_pdf import PDFIUM_LOCK

if TYPE_CHECKING:
    from pypdfium2 import PdfDocument

__all__ = ["PDFIUM_LOCK", "init_static_forms"]


def init_static_forms(document: PdfDocument) -> None:
    """Enable drawing existing AcroForm widgets before loading a page. No XFA or JS callbacks."""
    import pypdfium2.raw as pdfium_c

    if document.get_formtype() == pdfium_c.FORMTYPE_ACRO_FORM:
        document.init_forms(config=pdfium_c.FPDF_FORMFILLINFO(version=2, xfa_disabled=True))
