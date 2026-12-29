"""Portable cell instructions and value assignment (decision 0011)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .opening import stored_text

_CELL_TEXT_LIMIT = 32_767
_CELL = re.compile(r"\$?([A-Za-z]{1,3})\$?([1-9][0-9]{0,6})")


@dataclass(frozen=True)
class Cell:
    """A value (number, text, bool, None) or a formula (text starting with `=`), with the style
    given for it; an empty style means the cell keeps what it has or what `like_row` gives it."""

    value: Any
    style: dict[str, Any] = field(default_factory=dict)
    note: str | None = None
    text: bool = False


@dataclass(frozen=True)
class Block:
    sheet: str
    row: int
    col: int
    cells: list[list[Cell]]
    like_row: int | None = None
    fill_down_to: int | None = None
    like: tuple[int, int] | None = None


def _check_position(row: int, col: int, where: str) -> None:
    if not (1 <= row <= 1_048_576 and 1 <= col <= 16_384):
        raise ValueError(f"{where}: cell lies outside Excel's A1:XFD1048576 worksheet")


def split_cell(ref: str) -> tuple[int, int]:
    """`B3` -> (row 3, column 2)."""
    from openpyxl.utils import column_index_from_string

    match = _CELL.fullmatch(ref.strip())
    if not match:
        raise ValueError(f"{ref!r} is not a cell address like 'B3'")
    row, col = int(match.group(2)), column_index_from_string(match.group(1).upper())
    _check_position(row, col, ref)
    return row, col


def _inexact(number: int) -> bool:
    try:
        return int(float(number)) != number
    except OverflowError:
        return True


def set_value(target: Any, cell: Cell) -> None:
    typed = isinstance(cell.value, str) and (cell.text or not cell.value.startswith("="))
    target.value = stored_text(cell.value) if typed else cell.value
    if cell.text:
        target.data_type = "s"
