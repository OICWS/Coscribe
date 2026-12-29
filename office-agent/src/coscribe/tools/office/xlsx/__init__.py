"""Excel (.xlsx) tools, scoped to a single workspace root (decision 0011).

`Read` shows small sheets as tables with their layout; large sheets return an inventory,
and a requested rectangle has values, formulas, saved caches and formats. `WriteCells` writes
blocks of cells with their formulas and styles, a whole table
or workbook per call; `EditSpreadsheet` changes sheets, layout and objects. A block or an operation
is engine-neutral data (`blocks.py`), executed by openpyxl (`engine_openpyxl.py`,
`engine_objects.py`), then guarded against losses in a user's workbook (`guard.py`) and
checked (`findings.py`).

Formula values are computed by `calc.recalculate` with IronCalc, in-process, and written into
the file (decision 0012), so a viewer that does not calculate still sees them;
`RecalculateSpreadsheet` does it for a workbook written some other way.
"""

from __future__ import annotations

from .cell_text import displayed_text
from .check import workbook_findings
from .column_layout import sheet_default_width
from .csv_blocks import decode_csv
from .toolkit import SpreadsheetToolkit, edit_xlsx_copy, inspect_xlsx
from .tools import build_spreadsheet_tools

__all__ = [
    "SpreadsheetToolkit",
    "build_spreadsheet_tools",
    "decode_csv",
    "displayed_text",
    "edit_xlsx_copy",
    "inspect_xlsx",
    "sheet_default_width",
    "workbook_findings",
]
