"""Compile SVG pages or positioned HTML sections into editable PowerPoint slides."""

from .checker import check_deck
from .compiler import TITLE_ID, CompileReport, PageReport, compile_pages
from .section_format import SectionError
from .sections import check_sections, compile_sections

__all__ = [
    "TITLE_ID",
    "CompileReport",
    "PageReport",
    "SectionError",
    "check_deck",
    "check_sections",
    "compile_pages",
    "compile_sections",
]
