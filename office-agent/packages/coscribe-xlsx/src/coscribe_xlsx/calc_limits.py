"""What Excel does and the built-in calculator does not, seen from a workbook's own settings: a
filter that SUBTOTAL leaves out, precision as displayed, and array formulas.

Where the workbook can be put so that the calculator gives Excel's result, it is. Otherwise the
cells are named, with every formula that reads them, and their results are not used."""

from __future__ import annotations

import re
from collections.abc import Callable, Container, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import cached_property
from pathlib import Path
from typing import Any

from .affected import Area, Cell, Reached, References, Unsupported, _area, formulas, spread
from .calc_ranges import bounded_conditionals
from .number_text import exact, number_sections, pick_section

_SUBTOTAL = re.compile(r"\bSUBTOTAL\s*\(", re.IGNORECASE)
_WORD = re.compile(r"[\w.\\?]+")
_NOT_CODES = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]')


def _shown_exactly(value: float, number_format: str) -> bool:
    """Whether the number a cell shows is the number it holds. General
    rounds nothing for good. A time, a fraction or an exponent counts as rounded."""
    if number_format in ("General", "@"):
        return True
    try:
        held = exact(value)
        sections = number_sections(number_format)
        chosen, _ = pick_section(value, sections)
        if chosen is None:
            return False
        codes = _NOT_CODES.sub("", sections[chosen])
        if codes == "General":
            return True
        if re.search(r"[yYmMdDhHsS/]", codes):
            return held == held.to_integral_value()
        if re.search(r"[eE]", codes):
            return False
        if not re.search(r"[0#?]", codes):
            return True
        decimals = re.sub(r"[^0#?]", "", codes.partition(".")[2])
        thousands = re.search(r"[0#?.](,+)[^0#?.,]*$", codes)
        places = len(decimals) + 2 * codes.count("%") - 3 * len(thousands[1] if thousands else "")
        return held == held.quantize(Decimal(1).scaleb(-places))
    except InvalidOperation:
        return False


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
    amounts: dict[Cell, list[_AmountCheck]] = field(default_factory=dict)
    labels: dict[Cell, list[tuple[str, str]]] = field(default_factory=dict)

    @cached_property
    def book(self) -> Any:
        from .opening import open_workbook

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

    def rewrite_conditions(self, texts: dict[Cell, str], formulas_in_file: Iterable[str]) -> None:
        """Correct unequal IFS ranges and <>text comparisons in the calculation copy."""
        if not any(_CONDITIONAL.search(f) for f in formulas_in_file):
            return
        for cell, original, area in formulas(self.book):
            text = texts.get(cell, original)
            if not _CONDITIONAL.search(text):
                continue
            try:
                checks: list[_AmountCheck] = []
                labels: list[tuple[str, str]] = []
                changed = _conditions(self.book, cell[0], text, checks, labels)
                if labels:
                    self.labels[cell] = labels
                if checks:
                    self.amounts[cell] = checks
                if changed != text:
                    if area:
                        raise Unsupported("an array of conditional totals")
                    texts[cell] = changed
            except Unsupported:
                self.unsure.add(cell)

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

    def _check_labels(self, value_at: Callable[[Cell], Any]) -> None:
        """A stored text identifier can spell a number or date exactly.
        The calculator can include it even though the criterion excludes it.
        Inspect actual values, including formula results, once per sheet
        without expanding whole columns or reading unrelated sheets."""
        from .references import split_sheet_ref

        wanted: dict[str, dict[str, Reached]] = {}
        ranges = []
        for cell, labels in self.labels.items():
            for ref, label in labels:
                name, address = split_sheet_ref(ref, cell[0])
                if area := _area(address):
                    key = name.casefold()
                    found = wanted.setdefault(key, {}).setdefault(label, Reached(()))
                    ranges.append((cell, key, found, area))
        for sheet in self.book.worksheets:
            key = sheet.title.casefold()
            if not (targets := wanted.get(key)):
                continue
            for (row, column), source in sheet._cells.items():
                value = source.value
                if source.data_type == "f":
                    value = value_at((sheet.title, row, column))
                if isinstance(value, str) and value in targets:
                    targets[value].add((key, row, column))
        for cell, name, found, area in ranges:
            if found.touch(name, area):
                self.unsure.add(cell)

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
        # A formula can yield a Boolean even when its stored result was numeric.
        # Mark the original formula before propagating uncertainty through IFERROR.
        for cell, checks in self.amounts.items():
            if any(check.uncertain(self.book, cell[0], value_at) for check in checks):
                self.unsure.add(cell)
        if self.labels:
            self._check_labels(value_at)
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


_CONDITIONAL = re.compile(r"\b(?:(?:SUM|COUNT|AVERAGE)IFS?|(?:_xlfn\.)?(?:MAX|MIN)IFS)\s*\(", re.I)
_RECTANGLE = re.compile(r"\$?[A-Za-z]{1,3}\$?[0-9]+(?::\$?[A-Za-z]{1,3}\$?[0-9]+)?")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")


def _criterion_cell(book: Any, sheet: str, ref: str) -> str | None:
    """Read the criterion without creating a blank cell while formulas are being visited."""
    from .references import split_sheet_ref

    name, address = split_sheet_ref(ref, sheet)
    area = _area(address)
    if not area or ":" in address:
        return None
    owner = next((s for s in book.worksheets if name.casefold() == s.title.casefold()), None)
    if owner is None:
        return None
    cell = owner._cells.get((area[1], area[0]))
    if cell is None or cell.value is None:
        return ""
    if cell.data_type == "f" and isinstance(cell.value, str):
        # Only a quoted constant is known without trusting a saved result.
        if literal := re.fullmatch(r'="((?:[^"]|"")*)"', cell.value):
            return literal[1].replace('""', '"')
        if '"<>' in cell.value:
            raise Unsupported("a calculated text exclusion")
    return str(cell.value) if cell.data_type in ("s", "b", "n") else None


def _criterion(book: Any, sheet: str, tokens: list[Any]) -> str | None:
    """A literal, a plain text cell, or their concatenation such as "<>"&C2."""
    pieces = []
    for i, token in enumerate(tokens):
        if i % 2:
            if token.value != "&":
                return None
        elif token.subtype == "TEXT":
            pieces.append(token.value[1:-1].replace('""', '"'))
        elif token.subtype in ("NUMBER", "LOGICAL"):
            pieces.append(token.value)
        elif token.subtype == "RANGE":
            value = _criterion_cell(book, sheet, token.value)
            if value is None:
                return None
            pieces.append(value)
        else:
            return None
    return "".join(pieces)


def _text_comparison(criterion: str | None) -> bool:
    if not criterion or not criterion.startswith("<>"):
        return False
    value = criterion[2:]
    operand = value.strip()
    if value != operand and _NUMBER.fullmatch(operand):
        # The native predicate treats the padded number differently from
        # the bare number, while text equality includes matching numeric
        # cells. Do not publish either guess as a verified result.
        raise Unsupported("a number or a text label with surrounding whitespace")
    if operand.endswith("%") and _NUMBER.fullmatch(operand[:-1]):
        # A percent spelling may denote either a text code or a numeric
        # fractional value. The engine's native predicate skips numbers;
        # the text rewrite instead includes even the matching fraction.
        raise Unsupported("a percentage or a numeric-looking label")
    if re.search(r"[*?~]", value):
        return False  # Wildcards and escapes remain with the native predicate.
    if re.fullmatch(r"[0-9]+(?:[./-][0-9]+)+", operand) and not _NUMBER.fullmatch(operand):
        # Only the year can occupy more than two digits in a calendar
        # date. Codes with two long fields cannot be month/day/year in
        # any order. Keep the original spelling, including leading zeros.
        fields = re.split(r"[./-]", operand)
        if len(fields) > 3 or sum(len(part) > 2 for part in fields) > 1:
            return True
        if len(fields) == 2:
            raise Unsupported("a partial date or a numeric label")
    # Never let the calculator guess whether punctuation denotes text or a
    # date. In a mixed range it may silently skip all numbers even when the
    # operand does not match any cell. Only delegate known date spellings.
    if (
        re.search(r"[0-9][./-][0-9]", value)
        and re.fullmatch(r"[\d\W]+(?:E[+-]?\d+%?|T\d\d?:\d\d[\d:.,+-]*Z?|[AP]M)?", operand, re.I)
        and not _NUMBER.fullmatch(operand)
    ):
        if match := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", operand):
            year, month, day = map(int, match.groups())
        elif match := re.fullmatch(
            r"(\d{1,2})/(\d{1,2})/(\d{4})",
            operand,
            re.I,
        ):
            month, day, year = map(int, match.groups())
        else:
            raise Unsupported("a numeric-looking label or localized date")
        try:
            date(year, month, day)
        except ValueError as exc:
            raise Unsupported("a localized or invalid date") from exc
        return False
    # Numbers, dates, booleans, Excel errors, wildcards and bare <> have
    # separate predicates. Only ordinary literal text needs an equality test.
    return bool(
        value
        and not _NUMBER.fullmatch(value)
        and not value.startswith("#")
        and value.casefold() not in ("true", "false")
    )


def _shape(ref: str) -> tuple[int, int]:
    from openpyxl.utils import range_boundaries

    address = ref.rpartition("!")[2]
    if not _RECTANGLE.fullmatch(address):
        raise Unsupported("a non-static criteria range")
    left, top, right, bottom = range_boundaries(address)
    if left is None or top is None or right is None or bottom is None:
        raise Unsupported("an unbounded criteria range")
    width, height = right - left + 1, bottom - top + 1
    if min(width, height, top, left) < 1 or width * height > 100_000:
        raise Unsupported("an unbounded criteria range")
    return width, height


def _text_only(book: Any, sheet: str, ref: str) -> bool:
    from openpyxl.utils import coordinate_to_tuple

    from .references import split_sheet_ref

    name, address = split_sheet_ref(ref, sheet)
    if name not in book.sheetnames:
        return False
    width, height = _shape(ref)
    top, left = coordinate_to_tuple(address.partition(":")[0].replace("$", "").upper())
    cells = book[name]._cells
    return all(
        (c := cells.get((r, col))) is not None and c.data_type == "s" and c.value is not None
        for r in range(top, top + height)
        for col in range(left, left + width)
    )


def _filter_term(ref: str, criterion: str | None, term: str, excluded: str) -> str:
    if _text_comparison(criterion):
        assert criterion is not None
        literal = criterion[2:].replace('"', '""')
        # Errors in the criteria column also differ from ordinary text.
        # An error in a qualifying amount must still reach the aggregate.
        return f'IF(IFERROR({ref}="{literal}",FALSE),{excluded},{term})'
    if criterion and criterion[0] not in "<>=" and _text_comparison("<>" + criterion):
        literal = criterion.replace('"', '""')
        return f'IF(IFERROR({ref}="{literal}",FALSE),{term},{excluded})'
    if (
        criterion
        and (match := re.fullmatch(r"(>=|<=|>|<)(.+)", criterion))
        and _NUMBER.fullmatch(match[2])
    ):
        # A second numeric filter only compares numbers. In array comparisons
        # numbers sort before "", while blanks, text and booleans do not.
        return f'IF(IFERROR(({ref}{criterion})*({ref}<""),0),{term},{excluded})'
    raise Unsupported("an additional criteria predicate")


def _unequal_rectangles(book: Any, sheet: str, ranges: list[list[Any]]) -> bool:
    """Compare both dimensions without reading any cells or guessing a computed range."""
    from .references import split_sheet_ref

    shapes = set()
    for part in ranges:
        if len(part) != 1 or part[0].subtype != "RANGE":
            return False
        name, address = split_sheet_ref(part[0].value, sheet)
        if name != sheet and not any(name.casefold() == s.casefold() for s in book.sheetnames):
            return False
        area = _area(address)
        if area is None:
            return False
        left, top, right, bottom = area
        shapes.add((right - left + 1, bottom - top + 1))
    return len(shapes) > 1


def _average_range(term: str, shape: tuple[int, int]) -> str:
    """AVERAGEIF reads a rectangle the size of its criteria from the first amount."""
    from openpyxl.utils import get_column_letter

    prefix, sep, address = term.rpartition("!")
    area = _area(address)
    if not area:
        raise Unsupported("an invalid average range")
    left, top, _, _ = area
    width, height = shape
    right, bottom = left + width - 1, top + height - 1
    if right > 16384 or bottom > 1048576:
        raise Unsupported("an unbounded average range")
    return f"{prefix}{sep}{get_column_letter(left)}{top}:{get_column_letter(right)}{bottom}"


def _excluded(value: Any, criterion: str | None) -> bool:
    """Only skip a Boolean amount when a supported filter rules its row out."""
    if not criterion:
        return False
    if _text_comparison(criterion):
        return isinstance(value, str) and value.lower() == criterion[2:].lower()
    if match := re.fullmatch(r"(>=|<=|>|<)(.+)", criterion):
        if not _NUMBER.fullmatch(match[2]):
            return False
        if not isinstance(value, int | float) or isinstance(value, bool):
            return True
        limit = float(match[2])
        return {">": value <= limit, "<": value >= limit, ">=": value < limit, "<=": value > limit}[
            match[1]
        ]
    return not isinstance(value, str) or value.lower() != criterion.lower()


@dataclass
class _AmountCheck:
    """A rewritten average or extremum whose qualifying amounts must be unambiguous."""

    amount: str
    shape: tuple[int, int]
    filters: list[tuple[str, str | None]]

    def uncertain(self, book: Any, sheet: str, value_at: Callable[[Cell], Any]) -> bool:
        from .references import split_sheet_ref

        names = {name.casefold(): name for name in book.sheetnames}

        def start(ref: str) -> Cell:
            name, address = split_sheet_ref(ref, sheet)
            area = _area(address)
            if area is None or name.casefold() not in names:
                raise Unsupported("an unresolved conditional reference")
            return names[name.casefold()], area[1], area[0]

        try:
            owner, top, left = start(self.amount)
            tests = [(start(ref), criterion) for ref, criterion in self.filters]
        except Unsupported:
            return True
        width, height = self.shape
        for y in range(height):
            for x in range(width):
                if isinstance(value_at((owner, top + y, left + x)), bool) and not any(
                    _excluded(value_at((tab, row + y, col + x)), criterion)
                    for (tab, row, col), criterion in tests
                ):
                    return True
        return False


def _conditional(
    book: Any,
    sheet: str,
    name: str,
    args: list[list[Any]],
    checks: list[_AmountCheck],
    labels: list[tuple[str, str]],
) -> str | None:
    name = name.removeprefix("_XLFN.")
    if name in ("SUMIF", "AVERAGEIF"):
        if len(args) not in (2, 3):
            return None
        amount = args[-1] if len(args) == 3 else args[0]
        args = args[:2]
    elif name == "COUNTIF" and len(args) != 2:
        return None
    elif name not in ("COUNTIF", "COUNTIFS"):
        amount = args[0]
        if not amount:
            return None
        args = args[1:]
    else:
        amount = []
    if len(args) < 2 or len(args) % 2 or any(not part for part in args):
        return None
    ranges = args[::2]
    operands = [*ranges, amount] if amount else ranges
    # Excel never stretches an IFS range. Replace just the call
    # so IFERROR, arithmetic and dependents all see the same Excel error.
    if name.endswith("S") and _unequal_rectangles(book, sheet, operands):
        return "#VALUE!"
    criteria = [_criterion(book, sheet, part) for part in args[1::2]]
    if any(
        value is None and any(t.subtype == "TEXT" and t.value.startswith('"<>') for t in part)
        for part, value in zip(args[1::2], criteria, strict=True)
    ):
        raise Unsupported("a calculated text exclusion")
    for part, criterion in zip(ranges, criteria, strict=True):
        if (
            criterion
            and re.fullmatch(r"<>(?:0[0-9]+|[0-9]+(?:[./-][0-9]+)+)", criterion)
            and not _text_comparison(criterion)
            and len(part) == 1
            and part[0].subtype == "RANGE"
        ):
            labels.append((part[0].value, criterion[2:]))
    if not any(map(_text_comparison, criteria)):
        return None
    if any(len(a) != 1 or a[0].subtype != "RANGE" for a in operands):
        raise Unsupported("a calculated conditional range")
    return _calculate_conditional(
        book,
        sheet,
        name,
        [a[0].value for a in ranges],
        criteria,
        amount[0].value if amount else None,
        checks,
    )


def _calculate_conditional(
    book: Any,
    sheet: str,
    name: str,
    refs: list[str],
    criteria: list[str | None],
    amount: str | None,
    checks: list[_AmountCheck],
) -> str | None:
    refs, amount, bounded = bounded_conditionals(book, sheet, refs, amount, criteria)
    if bounded:
        shapes = {_shape(ref) for ref in refs + ([amount] if amount else [])}
        if len(shapes) != 1:
            if name.endswith("S"):
                return "#VALUE!"
            raise Unsupported("a stretched whole-column or table amount range")
    elif all(
        _text_only(book, sheet, r)
        for r, c in zip(refs, criteria, strict=True)
        if _text_comparison(c)
    ):
        return None
    return _aggregate(name, refs, criteria, amount, checks)


def _aggregate(
    name: str,
    refs: list[str],
    criteria: list[str | None],
    amount: str | None,
    checks: list[_AmountCheck],
) -> str | None:
    shape = _shape(refs[0])
    if name == "AVERAGEIF" and amount and _shape(amount) != shape:
        amount = _average_range(amount, shape)
    shapes = {_shape(r) for r in refs + ([amount] if amount else [])}
    if len(shapes) != 1:
        if (
            name == "SUMIF"
            and amount
            and all(a >= b for a, b in zip(_shape(amount), shape, strict=True))
        ):
            raise Unsupported("an oversized sum range")
        # Only the cell patch can expand a short SUMIF. The save guard
        # checks its proof. Unequal IFS ranges are a different calculation.
        return None
    # A zero would lower an average or a positive minimum, and raise a
    # negative maximum. These functions ignore text in an array.
    aggregate = name.partition("IF")[0] if amount else "SUM"
    excluded = "0" if aggregate == "SUM" else '""'
    # A single cell is a scalar. Applying AVERAGE, MIN or MAX to a
    # scalar empty string would give #VALUE! instead of the empty result.
    if shape == (1, 1):
        excluded = "#DIV/0!" if aggregate == "AVERAGE" else "0"
    term = "1"
    if amount:
        # An unadorned range inside IF becomes an implicit intersection
        # on import. Keep the amount an array without coercing text or
        # booleans to numbers. An error still reaches a matching row.
        term = f'IF({amount}<"",{amount}*1,{excluded})'
    for ref, criterion in zip(refs, criteria, strict=True):
        term = _filter_term(ref, criterion, term, excluded)
    if amount and aggregate != "SUM":
        checks.append(_AmountCheck(amount, shape, list(zip(refs, criteria, strict=True))))
    return term if shape == (1, 1) else f"{aggregate}({term})"


def _arguments(tokens: list[Any], start: int) -> tuple[list[list[Any]], int]:
    args: list[list[Any]] = [[]]
    depth = 0
    for i in range(start + 1, len(tokens)):
        token = tokens[i]
        if token.subtype == "OPEN":
            depth += 1
        elif token.subtype == "CLOSE":
            if not depth:
                for part in args:
                    while len(part) > 2 and part[0].type == part[-1].type == "PAREN":
                        part[:] = part[1:-1]
                return args, i
            depth -= 1
        elif token.type == "SEP" and not depth:
            args.append([])
            continue
        if token.type != "WHITE-SPACE":
            args[-1].append(token)
    raise Unsupported("an incomplete conditional formula")


_ARRAY_IF_AGGREGATES = frozenset({"AVERAGE", "MEDIAN", "COUNT"})
_SINGLE_CELL = re.compile(r"\$?[A-Za-z]{1,3}\$?[0-9]+")


def unverified_array_aggregate(text: str) -> bool:
    """An array IF result can be mistaken for zeros or for a nonnumeric value.

    Only called for XML array formulas. Token nesting matters: an outer IF
    selecting between ordinary totals or a quoted function name is harmless.
    A known scalar IF is not the array-result defect either.
    """
    from openpyxl.formula import Tokenizer
    from openpyxl.formula.tokenizer import TokenizerError

    if not re.search(r"\b(?:AVERAGE|MEDIAN|COUNT)\s*\(", text, re.I) or not re.search(
        r"\bIF\s*\(", text, re.I
    ):
        return False
    try:
        tokens = Tokenizer("=" + text).items
        parents: list[str] = []
        for i, token in enumerate(tokens):
            if token.type != "FUNC":
                continue
            if token.subtype == "CLOSE":
                parents.pop()
                continue
            name = token.value[:-1].upper().removeprefix("_XLFN.")
            if name == "IF" and any(parent in _ARRAY_IF_AGGREGATES for parent in parents):
                args, _ = _arguments(tokens, i)
                # Named ranges, arrays, mixed references and nested calls may
                # all produce arrays. Only plain single-cell IFs are known scalar.
                if any(
                    t.type in ("ARRAY", "FUNC")
                    or (
                        t.subtype == "RANGE"
                        and not _SINGLE_CELL.fullmatch(t.value.rpartition("!")[2])
                    )
                    for part in args
                    for t in part
                ):
                    return True
            parents.append(name)
    except (TokenizerError, Unsupported, IndexError):
        return True
    return False


def _conditions(
    book: Any,
    sheet: str,
    text: str,
    checks: list[_AmountCheck] | None = None,
    labels: list[tuple[str, str]] | None = None,
) -> str:
    from openpyxl.formula import Tokenizer
    from openpyxl.formula.tokenizer import TokenizerError

    try:
        tokens = Tokenizer("=" + text).items
    except (TokenizerError, IndexError) as exc:
        raise Unsupported("an unreadable conditional formula") from exc
    if checks is None:
        checks = []
    if labels is None:
        labels = []
    pieces = []
    previous = 0
    for i, t in enumerate(tokens):
        if (
            i < previous
            or t.type != "FUNC"
            or t.subtype != "OPEN"
            or not _CONDITIONAL.fullmatch(t.value)
        ):
            continue
        args, end = _arguments(tokens, i)
        changed = _conditional(book, sheet, t.value[:-1].upper(), args, checks, labels)
        if changed:
            pieces.append("".join(t.value for t in tokens[previous:i]))
            pieces.append(changed)
            previous = end + 1
    if not previous:
        return text
    return "".join(pieces) + "".join(t.value for t in tokens[previous:])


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
