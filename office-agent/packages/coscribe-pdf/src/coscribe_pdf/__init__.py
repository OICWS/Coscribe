"""Coscribe's PDF engine: the one PDF reader the app and the standalone packages share.

Page text uses PDFium. Comparison loads pypdf only on demand. Both run without the app."""

from ._lock import PDFIUM_LOCK
from .comparison import Comparison, Scope, compare, differences
from .snapshot import PageState, Snapshot, snapshot
from .text import Page, page_texts, read_pages, readable

__all__ = [
    "Comparison",
    "Scope",
    "compare",
    "differences",
    "PageState",
    "Snapshot",
    "snapshot",
    "PDFIUM_LOCK",
    "Page",
    "page_texts",
    "read_pages",
    "readable",
]
