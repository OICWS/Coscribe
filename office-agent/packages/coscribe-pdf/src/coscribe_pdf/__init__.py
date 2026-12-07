"""Coscribe's PDF engine: the one PDF reader the app and the standalone packages share.

It depends on `pypdfium2` only, never on the app or on a transport such as MCP, so every
place Coscribe reads a PDF gets the same pages, numbers and CJK check."""

from ._lock import PDFIUM_LOCK
from .text import Page, page_texts, read_pages, readable

__all__ = ["PDFIUM_LOCK", "Page", "page_texts", "read_pages", "readable"]
