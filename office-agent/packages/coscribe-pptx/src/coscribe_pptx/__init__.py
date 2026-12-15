"""Compile SVG pages or positioned HTML sections into editable PowerPoint slides."""

from .build import BuildReport, build_deck, check_file
from .checker import check_deck
from .compiler import TITLE_ID, CompileReport, PageReport, compile_pages
from .section_format import SectionError
from .sections import check_sections, compile_sections

__all__ = [
    "TITLE_ID",
    "BuildReport",
    "CompileReport",
    "PageReport",
    "SectionError",
    "build_deck",
    "check_deck",
    "check_file",
    "check_sections",
    "compile_pages",
    "compile_sections",
]
