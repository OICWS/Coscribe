"""Bounded worksheet reads without evaluating formulas or trusting their caches."""

from __future__ import annotations

import posixpath
import re
from contextlib import closing
from dataclasses import dataclass
from datetime import date, time, timedelta
from io import BytesIO
from typing import Literal

Value = str | float | int | bool | None
_MAX_CELLS = 1_000
_MAX_CHARACTERS = 160_000
_CELL = r"\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}"


class SheetReadError(ValueError):
    """A caller can report these input errors without exposing workbook contents."""


@dataclass
class CellReading:
    address: str
    value: Value = None
    formula: str | None = None
    cached_value: Value = None
    cache_status: Literal["unverified", "missing"] | None = None


@dataclass
class SheetReading:
    sheets: list[str]
    sheet: str | None
    cells: list[CellReading]


def _bounds(area: str) -> tuple[int, int, int, int]:
    from openpyxl.utils.cell import range_boundaries

    if not re.fullmatch(rf"{_CELL}(?::{_CELL})?", area):
        raise SheetReadError("Use an A1 address or rectangle such as B2:C5.")
    left, top, right, bottom = range_boundaries(area)
    if (
        left is None
        or top is None
        or right is None
        or bottom is None
        or not (1 <= left <= right <= 16384 and 1 <= top <= bottom <= 1048576)
    ):
        raise SheetReadError(
            "Choose a range within the worksheet in top-left to bottom-right order."
        )
    if (right - left + 1) * (bottom - top + 1) > _MAX_CELLS:
        raise SheetReadError("Read at most 1,000 cells at a time.")
    return left, top, right, bottom


def _value(value: object) -> Value:
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if value is None or isinstance(value, (str, int, float)):
        return value
    raise SheetReadError("This range contains an unsupported cell type.")


def _restore_empty_text(
    data: bytes, sheet: str, pending: dict[int, dict[int, CellReading]]
) -> None:
    """openpyxl maps both <v/> and an absent <v> to None. Check only ambiguous text caches."""
    from zipfile import ZipFile

    from lxml import etree
    from openpyxl.utils.cell import coordinate_to_tuple

    from .parts import NAMESPACE, sheet_parts

    metadata = ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")
    with ZipFile(BytesIO(data)) as archive:
        part = sheet_parts({name: archive.read(name) for name in metadata})[sheet]
        # ZIP member names are POSIX paths, including on Windows.
        with archive.open(posixpath.normpath(part)) as stream:
            last = max(pending)
            row_number = 0
            for _, row in etree.iterparse(
                stream, events=("end",), tag=NAMESPACE + "row", resolve_entities=False
            ):
                row_number = int(float(row.get("r"))) if row.get("r") else row_number + 1
                if targets := pending.pop(row_number, None):
                    column = 0
                    for cell in row.iterchildren(NAMESPACE + "c"):
                        address = cell.get("r")
                        column = coordinate_to_tuple(address)[1] if address else column + 1
                        if column in targets and cell.get("t") == "str":
                            value = cell.find(NAMESPACE + "v")
                            if value is not None and not value.text:
                                targets[column].cached_value = ""
                                targets[column].cache_status = "unverified"
                if not pending or row_number >= last:
                    break
                row.clear()
                while row.getprevious() is not None:
                    del row.getparent()[0]


def read_sheet(data: bytes, sheet: str | None = None, area: str | None = None) -> SheetReading:
    """List worksheets or return the given rectangle in row-major order, including blanks."""
    from openpyxl import load_workbook
    from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter

    if (area is None) != (sheet is None):
        raise SheetReadError("Supply both sheet and range, or omit both to list worksheets.")
    if area is not None:
        left, top, right, bottom = _bounds(area)
    with closing(load_workbook(BytesIO(data), read_only=True, keep_links=False)) as book:
        names = [ws.title for ws in book.worksheets]
        if sheet is None:
            return SheetReading(names, None, [])
        if sheet not in names:
            raise SheetReadError("Choose a worksheet from the list returned with path alone.")
        # Streaming worksheets may omit trailing empty rows.
        cells: dict[str, CellReading] = {}
        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                address = f"{get_column_letter(col)}{row}"
                cells[address] = CellReading(address)
        formulas: dict[str, CellReading] = {}
        for row_cells in book[sheet].iter_rows(top, bottom, left, right):
            for cell in row_cells:
                if cell.value is None:
                    continue
                item = cells[cell.coordinate]
                if cell.data_type == "f":
                    text = getattr(cell.value, "text", cell.value)
                    if not isinstance(text, str):
                        raise SheetReadError("This range contains an unsupported formula type.")
                    item.formula = text
                    item.cache_status = "missing"
                    formulas[item.address] = item
                else:
                    item.value = _value(cell.value)
    if formulas:
        empty_text: dict[int, dict[int, CellReading]] = {}
        # Use the same bytes for both passes, even if a file changes during the read.
        with closing(
            load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        ) as cached:
            for row_cells in cached[sheet].iter_rows(top, bottom, left, right):
                for cell in row_cells:
                    if cell.value is not None and cell.coordinate in formulas:
                        item = formulas[cell.coordinate]
                        item.cached_value = _value(cell.value)
                        item.cache_status = "unverified"
                    elif cell.data_type == "str" and cell.coordinate in formulas:
                        item = formulas[cell.coordinate]
                        r, c = coordinate_to_tuple(item.address)
                        empty_text.setdefault(r, {})[c] = item
        if empty_text:
            _restore_empty_text(data, sheet, empty_text)
    if (
        sum(
            len(str(v))
            for c in cells.values()
            for v in (c.value, c.formula, c.cached_value)
            if v is not None
        )
        > _MAX_CHARACTERS
    ):
        raise SheetReadError("The range contains too much text. Choose a smaller range.")
    return SheetReading(names, sheet, list(cells.values()))
