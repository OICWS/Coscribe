"""PDF read, search and write tools, scoped to a single workspace root.

Text comes from `pypdfium2` (see `text._pdf_page_texts` for why not `pdfplumber`); `write_pdf`
uses the same markdown subset as `WriteDocument` and renders it with `reportlab`, imported
lazily like every other heavy library here."""

from __future__ import annotations

from ..._pdfium import PDFIUM_LOCK
from .text import _pdf_page_texts as pdf_page_texts
from .toolkit import PdfToolkit
from .tools import build_pdf_tools

__all__ = ["PDFIUM_LOCK", "PdfToolkit", "build_pdf_tools", "pdf_page_texts"]
