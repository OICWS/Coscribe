"""Compile SVG pages or positioned HTML sections into editable PowerPoint slides."""

from .build import BuildReport, build_deck, check_file
from .checker import check_deck
from .compiler import TITLE_ID, CompileReport, PageReport, compile_pages
from .editing import (
    EditOperation,
    EditResult,
    StaleRevision,
    edit_deck,
)
from .file_edit import edit_copy, inspect_file, read_picture
from .geometry import Bounds
from .inspection import MAX_DECK_BYTES, DeckSnapshot, ShapeSnapshot, SlideSnapshot, inspect_deck
from .page_selection import PageProjection, edit_page_icon, inspect_page
from .pictures import MAX_ASSET_BYTES, validated_picture
from .section_format import SectionError
from .sections import check_sections, compile_sections
from .selection import SelectionNode
from .svg_to_section import convert_page
from .verification import VerificationError

__all__ = [
    "PageProjection",
    "SelectionNode",
    "inspect_page",
    "edit_page_icon",
    "convert_page",
    "MAX_ASSET_BYTES",
    "Bounds",
    "EditOperation",
    "EditResult",
    "StaleRevision",
    "VerificationError",
    "edit_deck",
    "edit_copy",
    "inspect_file",
    "read_picture",
    "validated_picture",
    "MAX_DECK_BYTES",
    "TITLE_ID",
    "BuildReport",
    "CompileReport",
    "DeckSnapshot",
    "PageReport",
    "SectionError",
    "ShapeSnapshot",
    "SlideSnapshot",
    "build_deck",
    "check_deck",
    "check_file",
    "check_sections",
    "compile_pages",
    "compile_sections",
    "inspect_deck",
]
