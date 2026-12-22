"""Read-only worksheet access and workbook comparison shared by the app and independent callers."""

from .compare import (
    Fields,
    Key,
    compare_fields,
    describe,
    full_calc_on_load,
    snapshot,
    table_binding,
)
from .reading import CellReading, SheetReadError, SheetReading, read_sheet
from .remainder import KINDS as UNTYPED_KINDS
from .scope import WITH_CELL, Differences, Scope

__all__ = [
    "CellReading",
    "Differences",
    "Fields",
    "Key",
    "UNTYPED_KINDS",
    "WITH_CELL",
    "Scope",
    "SheetReadError",
    "SheetReading",
    "compare_fields",
    "describe",
    "full_calc_on_load",
    "read_sheet",
    "snapshot",
    "table_binding",
]
