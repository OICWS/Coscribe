"""Bound exact whole-column and table data references for a calculation copy only."""

from __future__ import annotations

import re
from typing import Any

from .affected import Area, Unsupported, _area

_GROUPED_NUMBER = re.compile(r"[+-]?[0-9]+(?:,[0-9]+)+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?")
_WHOLE_COLUMN = re.compile(r"\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}")
_TABLE_DATA = re.compile(r"([^\[\]!]+)\[(?:([^\[\]#@',:]+)|\[#Data\],\[([^\[\]#@',:]+)\])\]", re.I)


def _explicit_range(sheet: str, area: Area) -> str:
    from openpyxl.utils import get_column_letter, quote_sheetname

    left, top, right, bottom = area
    return (
        f"{quote_sheetname(sheet)}!"
        f"${get_column_letter(left)}${top}:${get_column_letter(right)}${bottom}"
    )


def _table_data_range(book: Any, ref: str) -> str:
    """Resolve only explicit, single-column table data selectors, not dependency extents."""
    if match := _TABLE_DATA.fullmatch(ref):
        name, simple, data = match.groups()
        for sheet in book.worksheets:
            for table in sheet.tables.values():
                if table.displayName.casefold() != name.casefold():
                    continue
                names = [str(label).casefold() for label in table.column_names]
                label = (simple or data).casefold()
                if names.count(label) != 1:
                    break
                area = _area(table.ref)
                header = table.headerRowCount
                total = table.totalsRowCount or 0
                if (
                    area is None
                    or header not in (0, 1)
                    or total not in (0, 1)
                    or (table.totalsRowShown and not total)
                ):
                    break
                left, top, right, bottom = area
                column = left + names.index(label)
                first, last = top + header, bottom - total
                if column > right or first > last:
                    break
                return _explicit_range(sheet.title, (column, first, column, last))
    raise Unsupported("an unresolved table data column")


def bounded_conditionals(
    book: Any, sheet: str, refs: list[str], amount: str | None, criteria: list[str | None]
) -> tuple[list[str], str | None, bool]:
    """Bound a calculation copy without narrowing the formula's saved dependencies.

    For an amount aggregate, omitted trailing cells are blank on *every*
    operand and cannot contribute to these totals. Counting matching blanks
    has different semantics, so a whole-column count remains unsupported.
    """
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

    from .references import split_sheet_ref

    original = refs + ([amount] if amount else [])
    columns = [_WHOLE_COLUMN.fullmatch(split_sheet_ref(ref, sheet)[1]) for ref in original]
    if any(columns):
        if not amount or not all(columns):
            raise Unsupported("an unbounded count or mixed conditional range")
        names = {name.casefold(): name for name in book.sheetnames}
        areas: list[tuple[str, Area]] = []
        for ref in original:
            name, address = split_sheet_ref(ref, sheet)
            area = _area(address)
            if area is None or name.casefold() not in names:
                raise Unsupported("an unresolved whole column")
            areas.append((names[name.casefold()], area))
        last = 1
        for name, (left, _, right, _) in areas:
            for (row, col), cell in book[name]._cells.items():
                # Array spills or data tables can extend beyond their
                # currently stored cells after an edit.
                if isinstance(cell.value, (ArrayFormula, DataTableFormula)):
                    raise Unsupported("a whole column on a sheet with array results")
                if left <= col <= right and cell.value is not None:
                    last = max(last, row)
            if (right - left + 1) * last > 100_000:
                raise Unsupported("an unbounded criteria range")
        bounded = [
            _explicit_range(name, (left, 1, right, last)) for name, (left, _, right, _) in areas
        ]
    elif any("[" in ref for ref in original):
        bounded = [_table_data_range(book, ref) if "[" in ref else ref for ref in original]
    else:
        return refs, amount, False
    # Bug 424: a grouped number may match a numeric value rather than literal
    # text. Retain the former refusal only on these newly bounded ranges.
    if any(c and _GROUPED_NUMBER.fullmatch(c.removeprefix("<>").strip()) for c in criteria):
        raise Unsupported("a grouped number or a text label")
    return bounded[: len(refs)], bounded[-1] if amount else None, True
