"""The block operations executed with openpyxl: the engine that needs no Excel."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from copy import copy
from typing import TYPE_CHECKING, Any

from coscribe_xlsx import stored_text

from .blocks import Block, Cell

if TYPE_CHECKING:
    from openpyxl import Workbook
    from openpyxl.cell import Cell as ExcelCell
    from openpyxl.worksheet.worksheet import Worksheet


def sheet_for(workbook: Workbook, name: str) -> Worksheet:
    if name in workbook.sheetnames:
        found: Worksheet = workbook[name]
        return found
    for other in workbook.sheetnames:
        # openpyxl would add a number to the name, and the caller would not know.
        if other.casefold() == name.casefold():
            raise ValueError(f"The workbook has a sheet {other!r}; use that name")
    created: Worksheet = workbook.create_sheet(name)
    return created


def conflicts(workbook: Workbook, blocks: list[Block]) -> list[str]:
    """Cells a write would change that already hold something else; nothing is written over
    them unless the caller says so."""
    from openpyxl.cell import Cell as ExcelCell

    found: list[str] = []
    for block in blocks:
        if block.sheet not in workbook.sheetnames:
            continue
        sheet = workbook[block.sheet]
        for i, row in enumerate(block.cells, block.row):
            for j, cell in enumerate(row, block.col):
                source = ExcelCell(sheet, row=i, column=j, value=cell.value)
                if cell.text:
                    source.data_type = "s"
                there = sheet.cell(i, j)
                _check_value(there, source.value, source.data_type, found)
                if i == block.row + len(block.cells) - 1:
                    for target, value in _filled_cells(sheet, source, block.fill_down_to):
                        _check_value(target, value, source.data_type, found)
    return found


def _check_value(target: Any, value: Any, kind: str, found: list[str]) -> None:
    # openpyxl reads a saved date back as a datetime at midnight.
    if isinstance(target.value, dt.datetime) and type(value) is dt.date:
        value = dt.datetime.combine(value, dt.time())
    if target.value not in (None, "") and (target.value != value or target.data_type != kind):
        found.append(f"{target.parent.title}!{target.coordinate}={target.value!r}")


def _font(old: Any, style: dict[str, Any]) -> Any:
    font = copy(old)
    if "font" in style:
        font.name = style["font"]
        # The theme scheme and the font family describe the old face, not the one asked for.
        font.scheme = None
        font.family = None
    for field in ("size", "bold", "italic", "color"):
        if field in style:
            setattr(font, field, style[field])
    if "underline" in style:
        font.underline = "single" if style["underline"] else None
    return font


def _alignment(old: Any, style: dict[str, Any]) -> Any:
    alignment = copy(old)
    for key, field in (
        ("align", "horizontal"),
        ("valign", "vertical"),
        ("wrap", "wrap_text"),
        ("indent", "indent"),
    ):
        if key in style:
            setattr(alignment, field, style[key])
    return alignment


def _border(old: Any, sides: dict[str, str]) -> Any:
    from openpyxl.styles import Side

    border = copy(old)
    for name, kind in sides.items():
        line_style: Any = None if kind == "none" else kind
        setattr(border, name, Side(style=line_style, color="808080"))
    return border


def apply_style(target: Any, style: dict[str, Any]) -> None:
    from openpyxl.styles import PatternFill

    if style.keys() & {"font", "size", "bold", "italic", "underline", "color"}:
        target.font = _font(target.font, style)
    if style.keys() & {"align", "valign", "wrap", "indent"}:
        target.alignment = _alignment(target.alignment, style)
    if "fill" in style:
        target.fill = PatternFill("solid", fgColor=style["fill"])
    if "border" in style:
        target.border = _border(target.border, style["border"])
    if "num" in style:
        target.number_format = style["num"]


def _copy_look(source: Any, target: Any) -> None:
    target.font = copy(source.font)
    target.fill = copy(source.fill)
    target.border = copy(source.border)
    target.alignment = copy(source.alignment)
    target.number_format = source.number_format


def _put(sheet: Worksheet, row: int, col: int, cell: Cell, block: Block) -> Any:
    from openpyxl.comments import Comment

    target = sheet.cell(row, col)
    typed = isinstance(cell.value, str) and (cell.text or not cell.value.startswith("="))
    target.value = stored_text(cell.value) if typed else cell.value
    if cell.text:
        target.data_type = "s"
    if block.like_row is not None:
        _copy_look(sheet.cell(block.like_row, col), target)
    elif block.like is not None:
        _copy_look(sheet.cell(*block.like), target)
    apply_style(target, cell.style)
    if cell.note:
        target.comment = Comment(cell.note, "coscribe")
    return target


def _filled_cells(
    sheet: Worksheet, source: ExcelCell, end: int | None
) -> Iterator[tuple[Any, Any]]:
    """Use the same translated formula for the overwrite check and the saved cell."""
    from openpyxl.formula.translate import Translator

    if end is None or end <= source.row:
        return
    formula = (
        Translator(source.value, origin=source.coordinate) if source.data_type == "f" else None
    )
    for row in range(source.row + 1, end + 1):
        target = sheet.cell(row, source.column)
        yield target, formula.translate_formula(target.coordinate) if formula else source.value


def write_block(workbook: Workbook, block: Block) -> list[tuple[Any, bool]]:
    """Writes one block; returns each written cell with whether it was given a look (a style
    of its own, `like_row` or `like`), which the edit-style check needs."""
    sheet = sheet_for(workbook, block.sheet)
    written = []
    for i, row in enumerate(block.cells):
        for j, cell in enumerate(row):
            target = _put(sheet, block.row + i, block.col + j, cell, block)
            looked = bool(cell.style) or block.like_row is not None or block.like is not None
            written.append((target, looked))
    if not block.fill_down_to or not block.cells:
        return written
    last_row_start = len(written) - len(block.cells[-1])
    for source, _ in written[last_row_start:]:
        for filled, value in _filled_cells(sheet, source, block.fill_down_to):
            filled.value = value
            if source.data_type == "s":
                filled.data_type = "s"
            _copy_look(source, filled)
            written.append((filled, True))
    return written
