"""Public Word package comparison. Editing and publication belong to the caller."""

from .comparison import Comparison, Target, compare, differences
from .fields import Fields, body_fields, compare_fields, snapshot
from .inspection import (
    MAX_DOCX_BYTES,
    MAX_PARAGRAPHS,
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
    "open_document",
    "texts",
    "SYMBOLS",
    "Character",
    "Comparison",
    "DocumentSnapshot",
    "Fields",
    "Object",
    "ParagraphLocation",
    "ParagraphText",
    "Target",
    "body_fields",
    "compare",
    "compare_fields",
    "differences",
    "fields_into",
    "inspect_document",
    "read_paragraph",
    "shown_text",
    "snapshot",
    "unlinked",
    "untyped",
]
