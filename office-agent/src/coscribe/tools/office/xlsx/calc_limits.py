"""What Excel does and the built-in calculator does not, seen from a workbook's own settings: a
filter that SUBTOTAL leaves out, precision as displayed, and array formulas.

Where the workbook can be put so that the calculator gives Excel's result, it is. Otherwise the
cells are named, with every formula that reads them, and their results are not used."""

from __future__ import annotations

import operator
import re
from collections.abc import Callable, Container, Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import cached_property
from pathlib import Path
from typing import Any

from .affected import Area, Cell, Reached, References, Unsupported, formulas, spread

_SUBTOTAL = re.compile(r"\bSUBTOTAL\s*\(", re.IGNORECASE)
_WORD = re.compile(r"[\w.\\?]+")
_SECTION = re.compile(r';(?=(?:[^"]*"[^"]*")*[^"]*$)')
_CONDITION = re.compile(r"\[(<=|>=|<>|<|>|=)\s*(-?\d+(?:\.\d*)?)\]")
_COMPARE: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "=": operator.eq,
    "<>": operator.ne,
}
_NOT_CODES = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]')


def _sections(value: float, number_format: str) -> list[str]:
    """The parts of the format that may show the value: one, but with a condition of its own in
    the format also those without one."""
    parts = _SECTION.split(number_format)
    if not any(map(_CONDITION.search, parts)):
        number = parts[:3]
        if value < 0 and len(number) > 1:
            return [number[1]]
        return [number[2] if value == 0 and len(number) > 2 else number[0]]
    found = []
    for part in parts[:3]:
        condition = _CONDITION.search(part)
        if condition is None or _COMPARE[condition[1]](value, float(condition[2])):
            found.append(part)
        if condition is not None and part in found:
            break
    return found


def _shown_exactly(value: float, number_format: str) -> bool:
    """Whether the number a cell shows is the number it holds. General
    rounds nothing for good. A time, a fraction or an exponent counts as rounded."""
    if number_format in ("General", "@"):
        return True
    try:
        # Excel keeps 15 digits, so what a sum of decimals has beyond them is not a difference.
        held = Decimal(f"{value:.15g}")
        for section in _sections(value, number_format):
            codes = _NOT_CODES.sub("", section)
            if codes == "General":
                continue
            if re.search(r"[yYmMdDhHsS/]", codes):
                if held != held.to_integral_value():
                    return False
                continue
            if re.search(r"[eE]", codes):
                return False
            if not re.search(r"[0#?]", codes):
                continue
            decimals = re.sub(r"[^0#?]", "", codes.partition(".")[2])
            thousands = re.search(r"[0#?.](,+)[^0#?.,]*$", codes)
            places = (
                len(decimals) + 2 * codes.count("%") - 3 * len(thousands[1] if thousands else "")
            )
            if held != held.quantize(Decimal(1).scaleb(-places)):
                return False
    except InvalidOperation:
        return False
    return True


@dataclass
class Array:
    """An array formula that fills more than its own cell. A dynamic one sets its size itself."""

    area: Area
    dynamic: bool

    def cells(self, sheet: str) -> Iterable[Cell]:
        left, top, right, bottom = self.area
        return ((sheet, r, c) for r in range(top, bottom + 1) for c in range(left, right + 1))


@dataclass
class Limits:
    path: Path
    # The first cell of each array formula.
    arrays: dict[Cell, Array]
    as_displayed: bool
    totals: bool
    unsure: set[Cell] = field(default_factory=set)

    @cached_property
    def book(self) -> Any:
        from coscribe_xlsx import open_workbook

        return open_workbook(self.path)

    @cached_property
    def _references(self) -> References:
        return References(self.book)

    def rewritten_totals(self) -> dict[Cell, str]:
        """SUBTOTAL(9, ...) leaves out the rows a filter hides and counts those a person hid. The
        calculator counts both, and leaves out both for 109. So the second stands in for the
        first, unless a formula reads rows of both kinds."""
        if not self.totals:
            return {}
        filtered, by_hand = self._hidden_rows()
        if not filtered.cells:
            return {}
        names = [self.book.defined_names, *(s.defined_names for s in self.book.worksheets)]
        total_names = {
            name.casefold()
            for scope in names
            for name, defined in scope.items()
            if _SUBTOTAL.search(text := defined.attr_text or "")
            and _leaving_out_hidden(text) != text
        }
        rewritten = {}
        for cell, text, _ in formulas(self.book):
            if total_names.intersection(_WORD.findall(text.casefold())):
                self.unsure.add(cell)
            if not _SUBTOTAL.search(text):
                continue
            reads = self._references.read(text, cell)

            def hit(rows: Reached, reads: Any = reads) -> bool:
                areas = [(sheet, (1, top, 1, bottom)) for sheet, (_, top, _, bottom) in reads.areas]
                return bool(rows.cells) and (
                    reads.unknown or any(rows.touch(*area) for area in areas)
                )

            replaced = _leaving_out_hidden(text)
            if replaced == text or not hit(filtered):
                continue
            if replaced is None or hit(by_hand):
                self.unsure.add(cell)
            else:
                rewritten[cell] = replaced
        return rewritten

    def reads_any(self, cell: Cell, text: str, cells: Reached) -> bool:
        reads = self._references.read(text, cell)
        return bool(cells.cells) and (
            reads.unknown or any(cells.touch(*area) for area in reads.areas)
        )

    def _hidden_rows(self) -> tuple[Reached, Reached]:
        """Rows a filter hides and rows hidden by hand, each kept as a cell in column A.

        A file marks both the same way. Assumed, not checked in real Excel: Excel counts every
        hidden row in an active filter's range as filtered, unless a saved total shows otherwise
        (`calc._totals_disagree`). Testing the criteria instead would
        refuse correct edits, since a value changed after the filter ran can match and its row
        stays hidden."""
        from openpyxl.utils import range_boundaries

        filtered, by_hand = Reached(()), Reached(())
        for sheet in self.book.worksheets:
            ranges = []
            for found in (sheet.auto_filter, *(t.autoFilter for t in sheet.tables.values())):
                if found is not None and found.ref and found.filterColumn:
                    _, top, _, bottom = range_boundaries(found.ref)
                    ranges.append((top, bottom))
            for row, dimension in sheet.row_dimensions.items():
                if dimension.hidden:
                    inside = any(top < row <= bottom for top, bottom in ranges)
                    (filtered if inside else by_hand).add((sheet.title, row, 1))
        return filtered, by_hand

    def _find_rounded(self, value_at: Callable[[Cell], Any], changed: set[Cell]) -> None:
        """Put the inputs that show less than they hold in `changed`, and the formulas in
        `unsure`: for a cell that an array formula fills, the array formula."""
        filled = {
            where: cell
            for cell, array in self.arrays.items()
            for where in array.cells(cell[0])
            if where != cell
        }
        for where, cell in filled.items():
            if not self._exact(where, value_at(where)):
                self.unsure.add(cell)
        for sheet in self.book.worksheets:
            for (row, column), cell in sheet._cells.items():
                where = (sheet.title, row, column)
                # The calculator's value also for an input: a date there is the number Excel holds.
                if where not in filled and not self._exact(where, value_at(where)):
                    (self.unsure if cell.data_type == "f" else changed).add(where)

    def _exact(self, where: Cell, value: Any) -> bool:
        if not isinstance(value, int | float) or isinstance(value, bool):
            return True
        # A result gets a cell without a look of its own where the file has none.
        cell = self.book[where[0]]._cells.get(where[1:])
        return _shown_exactly(value, cell.number_format if cell else "General")

    def settle(self, value_at: Callable[[Cell], Any]) -> set[Cell]:
        """The formulas whose computed result may not be Excel's."""
        changed: set[Cell] = set()
        held = {
            (sheet.title, *at)
            for sheet in (self.book.worksheets if self.arrays else ())
            for at, own in sheet._cells.items()
            if own.value is not None
        }
        for cell, array in self.arrays.items():
            if not _fills(cell, array, value_at, held):
                self.unsure.add(cell)
        if self.as_displayed:
            self._find_rounded(value_at, changed)
        if not self.unsure and not changed:
            return set()
        try:
            found, _ = spread(self.book, changed, self.unsure, self._references)
            return found
        except Unsupported:
            # What reads these cells is not known, so no result is.
            return {
                (sheet.title, *at)
                for sheet in self.book.worksheets
                for at, cell in sheet._cells.items()
                if cell.data_type == "f"
            }


def _leaving_out_hidden(text: str) -> str | None:
    """`text` with each SUBTOTAL(9, ...) as SUBTOTAL(109, ...). None if a number is not plain."""
    from openpyxl.formula import Tokenizer

    parsed = Tokenizer("=" + text)
    tokens = parsed.items
    for i, token in enumerate(tokens):
        if token.type != "FUNC" or token.subtype != "OPEN" or not _SUBTOTAL.match(token.value):
            continue
        rest = [t for t in tokens[i + 1 :] if t.type != "WHITE-SPACE"][:2]
        if len(rest) < 2 or rest[0].subtype != "NUMBER" or rest[1].type != "SEP":
            return None
        if rest[0].value in map(str, range(1, 12)):
            rest[0].value = str(100 + int(rest[0].value))
    return "".join(token.value for token in tokens)


def _fills(
    cell: Cell, array: Array, value_at: Callable[[Cell], Any], held: Container[Cell]
) -> bool:
    """Whether the results have the size the file gives the array."""
    sheet, row, column = cell
    left, top, right, bottom = array.area
    others = [value_at(where) for where in array.cells(sheet) if where != cell]
    # Past the end of the results Excel shows #N/A, and it repeats a single row or column. The
    # calculator has #VALUE! for both, which a result can also be.
    if None in others or "#VALUE!" in others:
        return False
    # What stands next to the range is a result of the array unless the file has it there.
    beside = ((sheet, bottom + 1, left), (sheet, top, right + 1))
    return not array.dynamic or all(value_at(at) is None or at in held for at in beside)
