"""The list of what is ticked, for the checkboxes op's `list`: formulas that name each ticked
item in box order and close up when a box is cleared.

Beside each link cell go a running count of ticked boxes and the box's row and column in the
labelled block (and, with `list_with`, the row of its group's cell). Item n of the list is
`INDEX` of the labels at the position whose count is n: it reads the labels themselves, never a
copy, and no formula is an array formula. CHOOSE over every label cell would need no position
cells, but LibreOffice answers Err:508 to one with 126 arguments.
"""

from __future__ import annotations

from typing import Any

from openpyxl.utils.cell import (
    absolute_coordinate,
    column_index_from_string,
    coordinate_from_string,
    get_column_letter,
    quote_sheetname,
)

from .helpers import split_sheet_ref


def _ref(sheet: str, here: str, coordinate: str) -> str:
    prefix = "" if sheet == here else f"{quote_sheetname(sheet)}!"
    return prefix + absolute_coordinate(coordinate)


def _group_row(sheet: Any, row: int, column: int, top: int) -> int:
    """The row of the cell that labels `row`'s group: a merge's top cell, which may sit above the
    boxes, or else the nearest label at or above it within the boxes' rows, since a column
    grouped by eye leaves the cells under each label blank."""
    for merged in sheet.merged_cells.ranges:
        if merged.min_row <= row <= merged.max_row and merged.min_col <= column <= merged.max_col:
            return int(merged.min_row)
    for above in range(row, top - 1, -1):
        if sheet.cell(above, column).value not in (None, ""):
            return above
    return row


def _free(sheet: Any, coordinates: list[str], what: str, ours: str) -> None:
    """Refuse to write over content, except over this list's own earlier workings and formulas
    (the ones that read the same count column), so the op can be run again."""
    taken = [
        c
        for c in coordinates
        if sheet[c].value not in (None, "")
        and not (ours and isinstance(sheet[c].value, str) and ours in sheet[c].value)
    ]
    if taken:
        shown = ", ".join(taken[:5]) + (" ..." if len(taken) > 5 else "")
        raise ValueError(f"{what} would write over {shown}; choose empty cells")


def _count(link_column: str, link_row: int, i: int) -> str:
    link = f"{link_column}{link_row + i}"
    return f'=IF({link},COUNTIF({link_column}${link_row}:{link},TRUE),"")'


def _column(letter: str, offset: int) -> str:
    return get_column_letter(column_index_from_string(letter) + offset)


def write(workbook: Any, sheet: Any, cells: list[Any], links: list[tuple[str, str]],
          op: dict[str, Any]) -> None:  # fmt: skip
    """Write the cells beside the links and the list `op["list"]` asks for: from that cell down,
    one row per box; with `list_with` (a column such as "A") the label of each item's group in
    that column goes in the list's column and the item beside it."""
    list_sheet, start = split_sheet_ref(str(op["list"]), sheet.title)
    if list_sheet not in workbook.sheetnames:
        raise ValueError(f"no sheet named {list_sheet!r} for the list")
    target = workbook[list_sheet]
    column, first_row = coordinate_from_string(start.replace("$", "").upper())
    link_sheet = workbook[links[0][0]]
    link_column, link_row = coordinate_from_string(links[0][1])
    with_column = str(op.get("list_with") or "").strip().upper()
    item_column = _column(column, 1) if with_column else column
    beside = [_column(link_column, i) for i in range(1, 5 if with_column else 4)]
    last_link = link_row + len(links) - 1
    rows = range(first_row, first_row + len(cells))
    out = [f"{item_column}{r}" for r in rows]
    out += [f"{column}{r}" for r in rows] if with_column else []
    kept = [f"{c}{link_row + i}" for c in beside for i in range(len(links))]
    counts = _ref(link_sheet.title, list_sheet, f"{beside[0]}{link_row}:{beside[0]}{last_link}")
    rerun = all(
        link_sheet[f"{beside[0]}{link_row + i}"].value == _count(link_column, link_row, i)
        for i in range(len(links))
    )
    _free(link_sheet, [] if rerun else kept, "the cells beside the link cells", "")
    _free(target, out, "the list", counts)
    if link_sheet is target and set(kept) & set(out):
        raise ValueError(
            f"the {len(beside)} columns right of the link cells hold the list's counts and "
            "positions and would run into the list; put the link cells right of the list"
        )

    top, bottom = min(c.row for c in cells), max(c.row for c in cells)
    left, right = min(c.column for c in cells), max(c.column for c in cells)
    group_index = column_index_from_string(with_column) if with_column else 0
    group_rows = [_group_row(sheet, c.row, group_index, top) for c in cells] if with_column else []
    first_group = min([top, *group_rows])
    for i, cell in enumerate(cells):
        row = link_row + i
        link_sheet[f"{beside[0]}{row}"].value = _count(link_column, link_row, i)
        link_sheet[f"{beside[1]}{row}"].value = cell.row - top + 1
        link_sheet[f"{beside[2]}{row}"].value = cell.column - left + 1
        if with_column:
            link_sheet[f"{beside[3]}{row}"].value = group_rows[i] - first_group + 1

    def along(letter: str) -> str:
        return _ref(link_sheet.title, list_sheet, f"{letter}{link_row}:{letter}{last_link}")

    block = f"{get_column_letter(left)}{top}:{get_column_letter(right)}{bottom}"
    labels = _ref(sheet.title, list_sheet, block)
    groups = _ref(
        sheet.title, list_sheet, f"{with_column or 'A'}{first_group}:{with_column or 'A'}{bottom}"
    )
    for r in rows:
        nth = f"MATCH(ROWS(${column}${first_row}:{column}{r}),{along(beside[0])},0)"
        target[f"{item_column}{r}"].value = (
            f"=IFERROR(INDEX({labels},INDEX({along(beside[1])},{nth}),"
            f'INDEX({along(beside[2])},{nth}))&"","")'
        )
        if with_column:
            target[
                f"{column}{r}"
            ].value = f'=IFERROR(INDEX({groups},INDEX({along(beside[3])},{nth}))&"","")'
    _hide_if_only_ours(link_sheet, [link_column, *beside], range(link_row, last_link + 1))


def _hide_if_only_ours(sheet: Any, letters: list[str], rows: range) -> None:
    """Hide the link column and the columns beside it when they hold nothing else: they are the
    list's workings, not something to read. A column inside a multi-column `<col>` range stays
    shown: a second `<col>` overlapping it makes Excel repair the file."""
    for letter in letters:
        index = column_index_from_string(letter)
        if any(
            d.min is not None and d.max is not None and d.min <= index <= d.max and d.min != d.max
            for d in sheet.column_dimensions.values()
        ):
            continue
        others = (
            cell
            for row in sheet.iter_rows(min_col=index, max_col=index)
            for cell in row
            if cell.row not in rows and cell.value not in (None, "")
        )
        if next(others, None) is None:
            sheet.column_dimensions[letter].hidden = True
