"""The one lock around PDFium, which lives in the PDF engine so the app's renderers and its PDF
reader (and any other package in the same process) share it: see `coscribe_pdf._lock` for why."""

from __future__ import annotations

from coscribe_pdf import PDFIUM_LOCK

__all__ = ["PDFIUM_LOCK"]
