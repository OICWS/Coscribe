"""Resolve formula inputs for retaining caches and checking calendar dependencies."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import Any

from coscribe_xlsx import table_binding

Fields = Mapping[tuple[str, str, str], Any]
# Only these functions have inputs fully described by the static ranges below.
_STATIC = {"SUM", "SUMIF", "SUMIFS", "SUBTOTAL", "COUNT", "COUNTA", "AVERAGE", "MIN", "MAX"}


# Arithmetic and logical functions may be evaluated on either calendar even
# when we cannot restore a previous cache for them.
_NUMERIC = _STATIC | {
    "ABS",
    "AND",
    "AVERAGEIF",
    "AVERAGEIFS",
    "CEILING",
    "COUNTIF",
    "COUNTIFS",
    "FLOOR",
    "IF",
    "IFERROR",
    "INT",
    "MOD",
    "NOT",
    "OR",
    "POWER",
    "PRODUCT",
    "ROUND",
    "ROUNDDOWN",
    "ROUNDUP",
    "SQRT",
    "SUMPRODUCT",
    "TRUNC",
}


def _bounds(ref: str) -> tuple[int, int, int, int]:
    from openpyxl.utils.cell import range_boundaries

    left, top, right, bottom = range_boundaries(ref)
    if left is None or top is None or right is None or bottom is None:
        raise ValueError
    return left, top, right, bottom


class Precedents:
    def __init__(self, book: Any, before: Fields, computed: Fields) -> None:
        # Do not let a sparse workbook materialise an entire sheet to prove
        # that an unsupported formula may reuse a cached value.
        self._remaining = 250_000
        self.book = book
        self.before = before
        self.computed = computed
        self._seen: dict[tuple[str, str], bool] = {}
        self._independent: dict[tuple[str, str], bool] = {}
        self.tables = {
            table.displayName.casefold(): (sheet, table)
            for sheet in book.worksheets
            for table in sheet.tables.values()
        }

    def _column(self, owner: Any, ref: str, calendar: bool) -> tuple[Any, int, int, int]:
        from openpyxl.worksheet.cell_range import CellRange

        name, _, field = ref.partition("[")
        if name:
            sheet, table = self.tables[name.casefold()]
        else:
            sheet = owner.parent
            (table,) = [t for t in sheet.tables.values() if owner.coordinate in CellRange(t.ref)]
        key = (sheet.title, "table", table.displayName)
        if not calendar and self.before.get(key) != table_binding(table):
            raise ValueError
        left, top, _, bottom = _bounds(table.ref)
        first = top + (table.headerRowCount or 0)
        last = bottom - (table.totalsRowCount or 0)
        # Excel saves both the short @ spelling and the expanded #This Row selector.
        if field.startswith(("@", "[#This Row],")):
            if owner.parent != sheet or not first <= owner.row <= last:
                raise ValueError
            first = last = owner.row
            field = field.removeprefix("@").removeprefix("[#This Row],")
        # The rows without the heading and the total are also what a column stands for alone.
        field = field.removeprefix("[#Data],")
        label = field.removesuffix("]")
        if label.startswith("[") and label.endswith("]"):
            label = label[1:-1]
        column = left + table.column_names.index(label)
        return sheet, column, first, last

    def _inputs(self, cell: Any, *, calendar: bool = False) -> Iterator[Any]:
        from openpyxl.formula import Tokenizer

        tokens = Tokenizer(getattr(cell.value, "text", cell.value)).items
        sum_if = any(t.type == "FUNC" and t.value.upper() == "SUMIF(" for t in tokens)
        shape = None
        for token in tokens:
            if token.type == "FUNC" and token.subtype == "OPEN":
                if token.value[:-1].upper() not in (_NUMERIC if calendar else _STATIC):
                    raise ValueError
            if token.type != "OPERAND" or token.subtype != "RANGE":
                continue
            if "[" in token.value:
                sheet, left, top, bottom = self._column(cell, token.value, calendar)
                right = left
            else:
                name, _, ref = token.value.rpartition("!")
                sheet = self.book[name.strip("'").replace("''", "'")] if name else cell.parent
                if not re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?", ref):
                    raise ValueError
                left, top, right, bottom = _bounds(ref)
            if left > right or top > bottom:
                raise ValueError
            if sum_if:
                # SUMIF can read beyond its written sum range to match a larger
                # criteria range. Do not infer independence from unequal ranges.
                size = (bottom - top, right - left)
                if shape is not None and shape != size:
                    raise ValueError
                shape = size
            self._remaining -= (bottom - top + 1) * (right - left + 1)
            if self._remaining < 0:
                raise ValueError
            for row in range(top, bottom + 1):
                # SUBTOTAL(109, ...) also reads visibility, even when every
                # referenced cell is identical.
                old = self.before.get((sheet.title, "row", str(row)), {})
                current = sheet.row_dimensions.get(row)
                if not calendar and (old.get("hidden") == "1") != bool(current and current.hidden):
                    raise ValueError
                for col in range(left, right + 1):
                    yield sheet.cell(row, col)

    def epoch_independent(self, cell: Any) -> bool:
        """Only use the 1900 evaluator if every input is independent of the calendar."""
        from openpyxl.formula.tokenizer import TokenizerError

        kind: str = cell.data_type
        if kind != "f":
            return kind != "d"
        key = cell.parent.title, cell.coordinate
        if key in self._independent:
            return self._independent[key]
        self._independent[key] = False
        if isinstance(cell.value, str):
            try:
                self._independent[key] = all(
                    self.epoch_independent(c) for c in self._inputs(cell, calendar=True)
                )
            except (ValueError, KeyError, TokenizerError, RecursionError):
                return False
        return self._independent[key]

    def unchanged(self, cell: Any) -> bool:
        from openpyxl.formula.tokenizer import TokenizerError
        from openpyxl.worksheet.formula import ArrayFormula

        key = sheet, address = cell.parent.title, cell.coordinate
        if key in self._seen:
            return self._seen[key]
        # A cycle has no proof of unchanged inputs.
        self._seen[key] = False
        filled = (sheet, "recalculated", address)
        if cell.data_type != "f" and filled in self.before:
            # A cell that an array formula of another cell fills.
            self._seen[key] = self.computed.get(filled) == self.before[filled]
            return self._seen[key]
        previous = self.before.get((sheet, "cell", address))
        held = vars(cell.value) if isinstance(cell.value, ArrayFormula) else cell.value
        if previous != (None if held is None else (cell.data_type, held)):
            return False
        if cell.data_type == "f":
            cached = (sheet, "recalculated", address)
            if self.before.get(cached, ("e",))[0] not in {"n", "str", "b"}:
                return False
            if cached in self.computed and self.computed[cached] != self.before[cached]:
                return False
            try:
                inputs = self._inputs(cell)
                if not self.unchanged(next(inputs)) or not all(self.unchanged(c) for c in inputs):
                    return False
            except (ValueError, KeyError, TokenizerError, StopIteration, RecursionError):
                return False
        self._seen[key] = True
        return True
