"""Bounded, typed anchors for edits to physical Excel input cells."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Any

from .blocks import _CELL_TEXT_LIMIT, _inexact, split_cell
from .compare import Fields, snapshot
from .package import EditRefused, Source, load_source
from .parts import NAMESPACE as S
from .reading import SheetReadError, Value, cell_bounds, reading_value
from .scope import WITH_CELL

MAX_REPLACEMENTS = 100
MAX_TEXT = 160_000
_MIN_NONZERO = Decimal("2.2250738585072014e-308")
_MAX_NUMBER = Decimal("9.99999999999999e307")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")


@dataclass(frozen=True)
class InputCell:
    address: str
    value: Value
    formula: str | None
    number_format: str | None
    reason: str | None


@dataclass(frozen=True)
class WorkbookSnapshot:
    revision: str
    sheets: tuple[str, ...]
    sheet: str | None
    cells: tuple[InputCell, ...]


def checked_number(number: Decimal) -> Decimal:
    # Both a calculator and a schema-valid cache can carry a subnormal
    # number that Excel cannot retain as a nonzero value.
    if not number.is_finite() or (number and not _MIN_NONZERO <= number.copy_abs() <= _MAX_NUMBER):
        raise EditRefused("Expected a finite number in Excel's range.")
    return number


def stored_number(text: str | None) -> Decimal:
    # Decimal, int and float accept separators and non-ASCII digits. A reader
    # that stops at the first separator can show 1 for the same XML as 11.
    if text and _NUMBER.fullmatch(text):
        try:
            return checked_number(Decimal(text))
        except InvalidOperation:
            pass
    raise EditRefused("Unsupported number in the Excel XML.")


def check_value(value: Value) -> None:
    """Keep JSON booleans, numbers, literal text and blanks distinct, including on readback."""
    if value is None or type(value) is bool:
        return
    if type(value) is str:
        if not value:
            raise EditRefused("Use null to clear a cell. Empty text is ambiguous.")
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value):
            raise EditRefused("The text contains a character Excel cannot store.")
        if len(value.encode("utf-16-le")) > _CELL_TEXT_LIMIT * 2:
            raise EditRefused("Excel limits cell text to 32,767 characters.")
        return
    if type(value) not in (int, float):
        raise EditRefused("Use a literal string, number, boolean or null.")
    if type(value) is int and _inexact(value):
        raise EditRefused("Excel cannot store this integer exactly. Use text for an identifier.")
    number = checked_number(Decimal(str(value)))
    if len(number.normalize().as_tuple().digits) > 15:
        raise EditRefused("Excel keeps 15 significant digits. Use text for an identifier.")


def same_value(first: Value, second: Value) -> bool:
    return (type(first) is bool) == (type(second) is bool) and first == second


def _reason(ws: Any, cell: Any, node: Any, fields: Fields) -> str | None:
    from openpyxl.styles.numbers import is_date_format
    from openpyxl.utils import range_boundaries

    address = cell.coordinate
    if cell.data_type == "f" or node.find(S + "f") is not None:
        return "Formula cells are not inputs."
    if (ws.title, "recalculated", address) in fields:
        return "This cell belongs to a calculated range."
    if address in ws.merged_cells:
        return "This cell belongs to a merged range."
    if cell.hyperlink or any((ws.title, kind, address) in fields for kind in WITH_CELL):
        return "Rich text, linked cells and cell metadata are unsupported."
    if cell.data_type not in ("n", "b", "s", "inlineStr") or is_date_format(cell.number_format):
        return "Date, time, error or unsupported cell type."
    kind = node.get("t", "n")
    if (
        kind not in ("n", "b", "s", "inlineStr")
        or (kind == "b" and node.findtext(S + "v") not in ("0", "1"))
        or (kind != "inlineStr" and node.find(S + "is") is not None)
    ):
        return "Unsupported or ambiguous stored input type."
    if (
        set(node.attrib) - {"r", "s", "t"}
        or len(node) > 1
        or any(n.tag not in (S + "is", S + "v") for n in node)
    ):
        return "This cell has unsupported or ambiguous content."
    if kind == "inlineStr" and (len(node) != 1 or len(node[0]) != 1 or node[0][0].tag != S + "t"):
        return "Only plain inline text is supported."
    if any(len(value) or value.attrib for value in node.findall(S + "v")):
        return "This input has extra content inside its value."
    if kind == "inlineStr" and (
        len(node[0][0]) or set(node[0][0].attrib) - {"{http://www.w3.org/XML/1998/namespace}space"}
    ):
        return "This input has extra content inside its text."
    for table in ws.tables.values():
        left, top, right, bottom = range_boundaries(table.ref)
        if left <= cell.column <= right and top <= cell.row <= bottom:
            if (cell.row == top and table.headerRowCount != 0) or (
                cell.row == bottom and table.totalsRowCount
            ):
                return "Table headings and totals are not inputs."
            if table.tableColumns[cell.column - left].calculatedColumnFormula is not None:
                return "Calculated table columns are not inputs."
    try:
        if cell.data_type == "n" and cell.value is not None:
            if stored_number(node.findtext(S + "v")) != Decimal(str(cell.value)):
                return "This number cannot be read back exactly."
        check_value(reading_value(cell.value))
    except (EditRefused, SheetReadError) as error:
        return str(error)
    return None


def input_at(source: Source, fields: Fields, sheet: str, address: str) -> InputCell:
    ws = source.workbook[sheet]
    node = source.cells[sheet].get(address)
    cell = ws._cells.get(split_cell(address))
    if node is None or cell is None:
        return InputCell(address, None, None, None, "No existing input cell at this address.")
    reason = _reason(ws, cell, node, fields)
    if any(address in rule for rule in ws.data_validations.dataValidation) or any(
        address in rule for rule in source.extended_validations[sheet]
    ):
        reason = "This cell has an input validation rule."
    formula = None
    value = None
    if cell.data_type == "f":
        formula = cell.value if isinstance(cell.value, str) else getattr(cell.value, "text", None)
    else:
        value = reading_value(cell.value)
    return InputCell(address, value, formula, cell.number_format, reason)


def inspect_workbook(
    data: bytes, sheet: str | None = None, area: str | None = None
) -> WorkbookSnapshot:
    """List the sheets, or inspect an A1 rectangle with its original typed values and formats."""
    from openpyxl.utils import get_column_letter

    if (sheet is None) != (area is None):
        raise EditRefused("Supply both an exact worksheet name and an A1 range, or neither.")
    source = load_source(data)
    revision = sha256(data).hexdigest()
    names = tuple(source.parts)
    if sheet is None or area is None:
        return WorkbookSnapshot(revision, names, None, ())
    if sheet not in names:
        raise EditRefused("Worksheet not found. Use the exact inspected name.")
    try:
        left, top, right, bottom = cell_bounds(area)
        fields = snapshot(data, source.workbook)
        result = []
        remaining = MAX_TEXT
        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                cell = input_at(source, fields, sheet, f"{get_column_letter(col)}{row}")
                remaining -= sum(
                    len(s)
                    for s in (cell.value, cell.formula, cell.number_format)
                    if isinstance(s, str)
                )
                if remaining < 0:
                    raise EditRefused("Read at most 160,000 characters. Choose a smaller range.")
                result.append(cell)
        return WorkbookSnapshot(revision, names, sheet, tuple(result))
    except EditRefused:
        raise
    except SheetReadError as error:
        raise EditRefused(str(error)) from error
    except Exception as error:
        raise EditRefused("Cannot inspect a malformed or unsupported Excel worksheet.") from error
