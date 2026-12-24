"""Public Word package comparison. Editing and publication belong to the caller."""

from .comparison import Comparison, Target, compare, differences
from .fields import Fields, body_fields, compare_fields, snapshot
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

__all__ = [
    "SYMBOLS",
    "Character",
    "Comparison",
    "Fields",
    "Object",
    "ParagraphText",
    "Target",
    "body_fields",
    "compare",
    "compare_fields",
    "differences",
    "fields_into",
    "read_paragraph",
    "shown_text",
    "snapshot",
    "unlinked",
    "untyped",
]
