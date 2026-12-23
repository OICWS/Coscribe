"""Page text of a PDF, via PDFium."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

from ._lock import PDFIUM_LOCK


@dataclass(frozen=True)
class Page:
    number: int
    """Physical page number, from 1."""
    text: str
    cjk_radicals: bool
    """The text holds Kangxi radicals or compatibility ideographs where the page shows ordinary
    CJK characters (⽬ for 目), so copying or searching it fails; see `readable`."""


def page_texts(file_path: Path, start_page: int = 1, end_page: int = 0) -> list[tuple[int, str]]:
    """(1-based page number, text) pairs, via PDFium rather than pdfplumber: ~100x faster
    (650 pages in ~1.6s vs ~130s measured), and pdfplumber's pure-Python parsing holds the GIL
    for that whole time, stalling a server's event loop along with it. `end_page` 0 means
    through the last page."""
    import pypdfium2 as pdfium

    pages: list[tuple[int, str]] = []
    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(str(file_path))
        try:
            last = len(document) if end_page <= 0 else min(end_page, len(document))
            for index in range(max(start_page, 1), last + 1):
                page = document[index - 1]
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range()
                finally:
                    textpage.close()
                    page.close()
                # PDFium joins a hyphenated line break using U+FFFE instead of the printed dash.
                pages.append((index, text.replace("\ufffe", "-").replace("\r\n", "\n")))
        finally:
            document.close()
    return pages


def read_pages(file_path: Path, start_page: int = 1, end_page: int = 0) -> list[Page]:
    """The pages from `start_page` to `end_page`, each with its text and the CJK check."""
    return [
        Page(number, text, any(readable(c) != c for c in text))
        for number, text in page_texts(file_path, start_page, end_page)
    ]


def readable(character: str) -> str:
    """The ideograph a radical or compatibility code point stands for. Chrome's PDF output maps a
    Noto Sans CJK glyph it shares with a Kangxi radical to the radical (U+2F6C for 目), so the
    page shows 目录 while copying or searching it yields ⽬录."""
    code = ord(character)
    if 0x2E80 <= code <= 0x2FDF or 0xF900 <= code <= 0xFAFF:
        normal = unicodedata.normalize("NFKC", character)
        if len(normal) == 1:
            return normal
    return character
