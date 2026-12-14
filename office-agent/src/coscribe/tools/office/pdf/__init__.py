"""PDF read, search and write tools, scoped to a single workspace root.

Text comes from the shared PDF engine, `coscribe_pdf`; `WritePdf`
uses the same markdown subset as `WriteDocument` and renders it with `reportlab`, imported
lazily like every other heavy library here."""

from __future__ import annotations

from coscribe_pdf import PDFIUM_LOCK
from coscribe_pdf import page_texts as pdf_page_texts

from .approved import ApprovedInsert
from .toolkit import PdfToolkit
from .tools import build_pdf_tools

__all__ = ["PDFIUM_LOCK", "ApprovedInsert", "PdfToolkit", "build_pdf_tools", "pdf_page_texts"]
