"""Public Word package comparison. Editing and publication belong to the caller."""

from .comparison import Comparison, Target, compare, differences
from .fields import Fields, body_fields, compare_fields, snapshot
from .remainder import unlinked, untyped

__all__ = [
    "Comparison",
    "Fields",
    "Target",
    "body_fields",
    "compare",
    "compare_fields",
    "differences",
    "snapshot",
    "unlinked",
    "untyped",
]
