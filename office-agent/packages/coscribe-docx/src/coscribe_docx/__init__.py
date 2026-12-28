"""Inspect, compare and edit verified copies of existing Word packages."""

from .comparison import Comparison, Target, compare, differences
from .editing import EditRefused, EditResult, ParagraphReplacement, StaleRevision, edit_document
from .fields import Fields, body_fields, compare_fields, snapshot
from .file_edit import edit_copy, inspect_file
from .inspection import (
    MAX_DOCX_BYTES,
    MAX_PARAGRAPHS,
    MAX_TEXT,
    DocumentSnapshot,
    ParagraphLocation,
    inspect_document,
)
from .opening import LIST_MARKERS, open_document
from .remainder import unlinked, untyped
from .text_map import (
    SYMBOLS,
    Character,
    Object,
    ParagraphText,
    fields_into,
    read_paragraph,
    shown_text,
)
from .walk import Cell, Paragraph, Table, Text, Unread, blocks, texts

__all__ = [
    "Cell",
    "Paragraph",
    "Table",
    "Text",
    "Unread",
    "blocks",
    "LIST_MARKERS",
    "MAX_DOCX_BYTES",
    "MAX_PARAGRAPHS",
    "MAX_TEXT",
    "open_document",
    "texts",
    "SYMBOLS",
    "Character",
    "Comparison",
    "DocumentSnapshot",
    "EditRefused",
    "EditResult",
    "Fields",
    "Object",
    "ParagraphLocation",
    "ParagraphReplacement",
    "ParagraphText",
    "StaleRevision",
    "Target",
    "body_fields",
    "compare",
    "compare_fields",
    "differences",
    "edit_copy",
    "edit_document",
    "fields_into",
    "inspect_document",
    "inspect_file",
    "read_paragraph",
    "shown_text",
    "snapshot",
    "unlinked",
    "untyped",
]
