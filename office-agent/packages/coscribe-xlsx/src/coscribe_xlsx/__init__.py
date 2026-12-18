"""Read-only workbook comparison shared by the app and independent callers."""

from .compare import Fields, Key, describe, full_calc_on_load, snapshot, table_binding
from .scope import Differences, Scope

__all__ = [
    "Differences",
    "Fields",
    "Key",
    "Scope",
    "describe",
    "full_calc_on_load",
    "snapshot",
    "table_binding",
]
