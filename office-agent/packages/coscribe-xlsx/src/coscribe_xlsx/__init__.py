"""Read, edit and verify Excel copies from the app or a standalone installation."""

from .compare import (
    Fields,
    Key,
    chart_places,
    compare_fields,
    describe,
    full_calc_on_load,
    snapshot,
    table_binding,
)
from .editing import CellReplacement, EditResult, edit_workbook
from .file_edit import edit_copy, inspect_file
from .inspection import MAX_REPLACEMENTS, MAX_TEXT, InputCell, WorkbookSnapshot, inspect_workbook
from .opening import FormulaCaches, open_workbook, shown_text, stored_text, value_text
from .package import EditRefused, StaleRevision
from .parts import located_cells
from .reading import (
    CellReading,
    SheetReadError,
    SheetReading,
    cell_bounds,
    read_sheet,
    reading_value,
)
from .remainder import KINDS as UNTYPED_KINDS
from .schema_order import write_in_schema_order
from .scope import WITH_CELL, Differences, Scope

__all__ = [
    "cell_bounds",
    "CellReading",
    "CellReplacement",
    "chart_places",
    "compare_fields",
    "describe",
    "Differences",
    "edit_copy",
    "edit_workbook",
    "EditRefused",
    "EditResult",
    "Fields",
    "FormulaCaches",
    "full_calc_on_load",
    "InputCell",
    "inspect_file",
    "inspect_workbook",
    "Key",
    "located_cells",
    "MAX_REPLACEMENTS",
    "MAX_TEXT",
    "open_workbook",
    "read_sheet",
    "reading_value",
    "Scope",
    "SheetReadError",
    "SheetReading",
    "shown_text",
    "snapshot",
    "StaleRevision",
    "stored_text",
    "table_binding",
    "UNTYPED_KINDS",
    "value_text",
    "WITH_CELL",
    "WorkbookSnapshot",
    "write_in_schema_order",
]
