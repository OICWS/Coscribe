"""The deck engine: a deck's page sources (SVG) compiled into native PowerPoint shapes, checked,
and rebuilt only while the .pptx is still what they built (decision 0010).

`tool.py` is its one tool, `BuildPresentation`. New decks are built with it: the coordinator's
instructions say so, and the built-in skill "PPTX Pages" (`builtin_skills/pptx-pages/`) is the
guide the agent loads first.

`coscribe_pptx` compiles SVG pages and positioned HTML sections (decision 0015).
The app can convert an SVG slide into a section for editing (decision 0016) and
a deck's folder may hold both kinds.
"""

from coscribe_pptx.checker import check_deck
from coscribe_pptx.compiler import TITLE_ID, CompileReport, PageReport, compile_pages
from coscribe_pptx.sections import check_sections, compile_sections

from .build import (
    MANIFEST,
    BuildReport,
    DeckChangedError,
    build_deck,
    built_from_pages,
    convert_slide,
    page_files,
    slide_hashes,
)
from .source_text import source_text
from .svg_to_section import convert_page

__all__ = [
    "MANIFEST",
    "TITLE_ID",
    "BuildReport",
    "CompileReport",
    "DeckChangedError",
    "PageReport",
    "build_deck",
    "built_from_pages",
    "check_deck",
    "check_sections",
    "compile_pages",
    "compile_sections",
    "convert_page",
    "convert_slide",
    "page_files",
    "slide_hashes",
    "source_text",
]
