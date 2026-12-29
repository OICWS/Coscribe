"""Which formulas a changed cell can reach, from what each formula reads.

The answer may name a formula too many, never one too few: what cannot be read from the text of
a formula counts as affected, as Excel itself treats the volatile functions.

An add-in or a macro is the exception. It counts by the cells its call names, because Excel works it
out again for those alone unless its code asks for more. `foreign` lists the formulas with one."""

from __future__ import annotations

import re
from bisect import bisect_left, insort
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

# left, top, right, bottom
Area = tuple[int, int, int, int]
Cell = tuple[str, int, int]

_LAST_ROW, _LAST_COLUMN = 1_048_576, 16_384
_VOLATILE = frozenset(
    "NOW TODAY RAND RANDARRAY RANDBETWEEN CELL EVALUATE INDIRECT INFO OFFSET".split(),
)
# They read past the range they are given, up to the size of the other one.
_STRETCHING = {"SUMIF", "AVERAGEIF"}
_CELLS = re.compile(r"(\$?)([A-Z]{1,3})(\$?)([0-9]+)(?::(\$?)([A-Z]{1,3})(\$?)([0-9]+))?", re.I)
_COLUMNS = re.compile(r"(\$?)([A-Z]{1,3}):(\$?)([A-Z]{1,3})", re.I)
_ROWS = re.compile(r"(\$?)([0-9]+):(\$?)([0-9]+)")
_INDEX_END = re.compile(r":\s*INDEX\s*\(", re.I)
_SUMIF = re.compile(r"\bSUMIF\s*\(", re.I)
_MAX_PASSES = 40
_MAX_FILLED = 100_000


def address(cell: Cell) -> str:
    from openpyxl.utils import get_column_letter

    return f"{get_column_letter(cell[2])}{cell[1]}"


class Unsupported(Exception):
    """This edit needs the writer that rebuilds the whole workbook."""


@dataclass
class Reads:
    areas: set[tuple[str, Area]] = field(default_factory=set)
    # Some input could not be told from the text.
    unknown: bool = False
    needs_cache: bool = False
    expanded: str | None = None


def _index_area(start: str, arguments: list[Any]) -> Area | None:
    """The rectangle from a fixed cell to every possible result of INDEX.

    A single local range must be the entire first argument. Its nearest corner
    can be several rows or columns away from the start of the outer range.
    """
    if ":" in start or len(arguments) != 2 or arguments[1].value != ",":
        return None
    if not start.isascii() or not arguments[0].value.isascii():
        return None
    first = _area(start)
    last = _area(arguments[0].value)
    if first is None or last is None:
        return None
    return (
        min(first[0], last[0]),
        min(first[1], last[1]),
        max(first[2], last[2]),
        max(first[3], last[3]),
    )


def _expand_sumif(tokens: list[Any], start: int, replacements: dict[int, str]) -> None:
    """Excel extends a short sum range to the size of the criteria range."""
    from openpyxl.utils import get_column_letter

    # A criterion may itself contain calls, arrays or commas inside text.
    args: list[list[int]] = [[]]
    depth = 0
    for i in range(start + 1, len(tokens)):
        token = tokens[i]
        if token.subtype == "CLOSE" and not depth:
            break
        if token.subtype == "ARG" and not depth:
            args.append([])
        elif token.type != "WHITE-SPACE":
            args[-1].append(i)
        depth += (token.subtype == "OPEN") - (token.subtype == "CLOSE")
    if len(args) != 3:
        return
    first, _, target = args
    while len(target) > 2 and tokens[target[0]].type == tokens[target[-1]].type == "PAREN":
        target = target[1:-1]
    if len(target) != 1:
        if target and tokens[target[0]].value.upper() in {"INDEX(", "OFFSET(", "INDIRECT("}:
            raise Unsupported("a calculated SUMIF start")
        return
    pos = target[0]
    prefix, sep, ref = tokens[pos].value.rpartition("!")
    area = _area(ref)
    if not area:
        return
    criteria = tokens[first[0]].value.rpartition("!")[2] if len(first) == 1 else ""
    source = _area(criteria)
    if not source:
        if area[:2] == area[2:]:
            raise Unsupported("an unknown SUMIF criteria range")
        return
    left, top, right, bottom = source
    col, row, last_col, last_row = area
    end_col, end_row = col + right - left, row + bottom - top
    # IronCalc needs explicit ranges even for a single cell on both sides.
    if ":" not in criteria and (left, top) == (right, bottom):
        replacements[first[0]] = tokens[first[0]].value + ":" + criteria
    if last_col >= end_col and last_row >= end_row and ":" in ref:
        return
    if (
        end_col > _LAST_COLUMN
        or end_row > _LAST_ROW
        or (right - left + 1) * (bottom - top + 1) > _MAX_FILLED
    ):
        raise Unsupported("an unbounded SUMIF expansion")
    replacements[pos] = (
        f"{prefix}{sep}{get_column_letter(col)}{row}:{get_column_letter(end_col)}{end_row}"
    )


class References:
    def __init__(self, workbook: Any) -> None:
        self._sheets = {name.casefold(): name for name in workbook.sheetnames}
        self._tables = {
            table.displayName.casefold(): (sheet.title, table)
            for sheet in workbook.worksheets
            for table in sheet.tables.values()
        }
        # The cells read so far whose formula calls something that Excel itself does not have.
        self.foreign: set[Cell] = set()
        # Each name with its text by the sheet it belongs to, "" for the whole workbook.
        self._names: dict[str, dict[str, str]] = defaultdict(dict)
        for sheet, names in [("", workbook.defined_names)] + [
            (sheet.title, sheet.defined_names) for sheet in workbook.worksheets
        ]:
            for name, defined in names.items():
                if defined.function or defined.vbProcedure:
                    continue
                self._names[name.casefold()][sheet] = defined.attr_text
        self._named_range_call = any(
            _INDEX_END.search(text) or _SUMIF.search(text)
            for names in self._names.values()
            for text in names.values()
            if text
        )

    def calculation_text(self, text: str, owner: Cell) -> str | None:
        """Text for the calculation copy, or None if only an untouched cache is safe."""
        if not self._named_range_call and not _INDEX_END.search(text) and not _SUMIF.search(text):
            return text
        reads = self.read(text, owner)
        return None if reads.needs_cache else reads.expanded or text

    def read(self, formula: str, owner: Cell | None = None) -> Reads:
        """`formula` without its `=`. A chart or a control has no owner."""
        found = Reads()
        self._read(formula, owner, found, ())
        return found

    def _read(
        self, formula: str, owner: Cell | None, found: Reads, inside: tuple[str, ...]
    ) -> None:
        from openpyxl.formula import Tokenizer
        from openpyxl.formula.tokenizer import TokenizerError
        from openpyxl.utils import FORMULAE

        try:
            tokens = Tokenizer("=" + formula).items
        except (TokenizerError, IndexError):
            found.unknown = True
            found.needs_cache |= bool(_INDEX_END.search(formula) or _SUMIF.search(formula))
            return
        if _INDEX_END.search(formula):
            # A quoted example in a formula is just text.
            code = "".join(t.value if t.subtype != "TEXT" else '""' for t in tokens)
            found.needs_cache |= bool(_INDEX_END.search(code))
        replacements: dict[int, str] = {}
        stretch = False
        for i, token in enumerate(tokens):
            if token.type == "FUNC" and token.subtype == "OPEN":
                called = token.value[:-1].upper()
                if (
                    owner
                    and not inside
                    and called.endswith(":INDEX")
                    and "index" not in self._names
                    and (area := _index_area(token.value.rpartition(":")[0], tokens[i + 1 : i + 3]))
                ):
                    # The remaining tokens still contribute all selector dependencies.
                    found.areas.add((owner[0], area))
                    continue
                name = called.removeprefix("_XLFN.").removeprefix("_XLWS.")
                stretch |= name in _STRETCHING
                if name == "SUMIF":
                    try:
                        _expand_sumif(tokens, i, replacements)
                        if replacements and (inside or "sumif" in self._names):
                            found.needs_cache = True
                    except Unsupported:
                        found.needs_cache = True
                # A range with no static bound can reach beyond its written operands.
                found.unknown |= name in _VOLATILE or name.startswith("GET.") or ":" in name
                if name.rpartition("!")[2].casefold() in self._names:
                    # A name can stand for a LAMBDA with inputs of its own.
                    self._operand(token.value[:-1], owner, found, inside)
                elif owner and name not in FORMULAE and not called.startswith(("_XLFN.", "_XLPM.")):
                    self.foreign.add(owner)
            elif token.type == "OPERAND" and token.subtype == "RANGE":
                self._operand(token.value, owner, found, inside)
        if replacements and not inside:
            found.expanded = "".join(
                replacements.get(i, t.value or "") for i, t in enumerate(tokens)
            )
        # Inside a name, the ranges it is called with are not known here.
        found.unknown |= stretch and bool(inside)
        if stretch and found.areas:
            # The range to add up may start at any of these cells: SUMIF(A1:A2,1,INDEX(B1:B2,2)).
            wide = max(right - left for _, (left, _, right, _) in found.areas)
            tall = max(bottom - top for _, (_, top, _, bottom) in found.areas)
            found.areas = {
                (sheet, (left, top, right + wide, bottom + tall))
                for sheet, (left, top, right, bottom) in found.areas
            }

    def _operand(
        self, text: str, owner: Cell | None, found: Reads, inside: tuple[str, ...]
    ) -> None:
        prefix, _, ref = text.rpartition("!")
        prefix = prefix.removeprefix("'").removesuffix("'").replace("''", "'")
        if re.match(r"\[[1-9]", prefix) or text.lower().startswith("_xlpm."):
            # Another file, or a name that LET or LAMBDA gives a value inside this formula.
            return
        if "[" in ref and not prefix:
            area = self._table(ref, owner)
        elif prefix and prefix.casefold() not in self._sheets:
            area = None
        else:
            sheet = self._sheets[prefix.casefold()] if prefix else owner[0] if owner else ""
            plain = _area(ref)
            if plain is None:
                # A name inside a name may belong to the sheet of either, so take every one.
                self._name(ref, None if inside and not prefix else sheet, owner, found, inside)
                return
            # A name keeps an address without `$` relative to the cell that uses it.
            loose = inside and not (prefix and _fixed(ref))
            area = (sheet, plain) if sheet and not loose else None
        if area is None:
            found.unknown = True
        else:
            found.areas.add(area)

    def _name(
        self,
        name: str,
        sheet: str | None,
        owner: Cell | None,
        found: Reads,
        inside: tuple[str, ...],
    ) -> None:
        key = name.casefold()
        if key in self._tables:
            where, table = self._tables[key]
            found.areas.add((where, _bounds(table.ref)))
            return
        known = self._names.get(key, {})
        texts = [*known.values()] if sheet is None else [known.get(sheet) or known.get("")]
        for text in texts or [None]:
            if not text or key in inside:
                found.unknown = True
                return
            self._read(text.lstrip("="), owner, found, (*inside, key))

    def _table(self, ref: str, owner: Cell | None) -> tuple[str, Area] | None:
        name, _, rest = ref.partition("[")
        if name:
            sheet, table = self._tables.get(name.casefold(), ("", None))
        else:
            sheet, table = next(
                (
                    (where, table)
                    for where, table in self._tables.values()
                    if owner and where == owner[0] and _inside(owner, _bounds(table.ref))
                ),
                ("", None),
            )
        if table is None:
            return None
        left, top, right, bottom = _bounds(table.ref)
        if "'" in rest:
            # An apostrophe makes `@`, `#` or a bracket part of a heading. Take the whole table.
            return sheet, (left, top, right, bottom)
        parts = [part.removeprefix("@") for part in re.findall(r"[^\[\]]+", rest)]
        columns = [part for part in parts if part not in (",", ":", "", ", ") and part[0] != "#"]
        own_row = "@" in rest or "#This Row" in parts
        if own_row and owner and sheet == owner[0] and top <= owner[1] <= bottom:
            top = bottom = owner[1]
        labels = [str(label) for label in table.column_names]
        if columns and all(column in labels for column in columns):
            numbers = [left + labels.index(column) for column in columns]
            left, right = min(numbers), max(numbers)
        return sheet, (left, top, right, bottom)


def _inside(cell: Cell, area: Area) -> bool:
    left, top, right, bottom = area
    return top <= cell[1] <= bottom and left <= cell[2] <= right


def _bounds(ref: str) -> Area:
    area = _area(ref)
    if area is None:
        raise Unsupported(f"the range {ref}")
    return area


def _fixed(ref: str) -> bool:
    return all(part.startswith("$") for part in ref.split(":")) and not re.search(
        r"[A-Za-z][0-9]", ref
    )


def _area(ref: str) -> Area | None:
    from openpyxl.utils import column_index_from_string as number

    try:
        if match := _CELLS.fullmatch(ref):
            columns = [number(match[2]), number(match[6] or match[2])]
            rows = [int(match[4]), int(match[8] or match[4])]
        elif match := _COLUMNS.fullmatch(ref):
            columns, rows = [number(match[2]), number(match[4])], [1, _LAST_ROW]
        elif match := _ROWS.fullmatch(ref):
            columns, rows = [1, _LAST_COLUMN], [int(match[2]), int(match[4])]
        else:
            return None
    except ValueError:
        return None
    if max(columns) > _LAST_COLUMN or max(rows) > _LAST_ROW or min(rows) < 1:
        return None
    return min(columns), min(rows), max(columns), max(rows)


class Reached:
    """The cells whose value may differ after the edit."""

    def __init__(self, cells: Iterable[Cell]) -> None:
        self._rows: dict[str, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
        self.cells: set[Cell] = set()
        for cell in cells:
            self.add(cell)

    def add(self, cell: Cell) -> None:
        self.cells.add(cell)
        insort(self._rows[cell[0]][cell[2]], cell[1])

    def touch(self, sheet: str, area: Area) -> bool:
        left, top, right, bottom = area
        columns = self._rows.get(sheet)
        if not columns:
            return False
        near = columns if len(columns) <= right - left else range(left, right + 1)
        for column in near:
            if left <= column <= right and (rows := columns.get(column)):
                first = bisect_left(rows, top)
                if first < len(rows) and rows[first] <= bottom:
                    return True
        return False


def formulas(workbook: Any) -> Iterator[tuple[Cell, str, Area | None]]:
    """Every formula with the range it fills, where it fills one."""
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

    for sheet in workbook.worksheets:
        for (row, column), cell in sheet._cells.items():
            if cell.data_type != "f":
                continue
            value: Any = cell.value
            area = None
            if isinstance(value, DataTableFormula):
                raise Unsupported("a what-if data table")
            if isinstance(value, ArrayFormula):
                value, area = value.text or "", _bounds(value.ref)
            yield (sheet.title, row, column), str(value).removeprefix("="), area


def reached(
    workbook: Any,
    changed: Iterable[Cell],
    stale: Iterable[Cell],
    references: References | None = None,
) -> set[Cell]:
    """The formulas that `changed` cells can reach. `stale` ones have to be worked out anyway."""
    found, filled = spread(workbook, changed, stale, references)
    if any(filled.get(cell) for cell in found):
        raise Unsupported("an affected array formula")
    return found


def spread(
    workbook: Any,
    changed: Iterable[Cell],
    stale: Iterable[Cell],
    references: References | None = None,
) -> tuple[set[Cell], dict[Cell, Area | None]]:
    """The same with array formulas, and the range each formula fills."""
    references = references or References(workbook)
    hits = Reached({*changed, *(stale := set(stale))})
    waiting: list[tuple[Cell, set[tuple[str, Area]]]] = []
    found = set(stale)
    filled: dict[Cell, Area | None] = {}

    def hit(cell: Cell) -> None:
        found.add(cell)
        hits.add(cell)
        if area := filled.get(cell):
            left, top, right, bottom = area
            if (right - left + 1) * (bottom - top + 1) > _MAX_FILLED:
                raise Unsupported("a very large array formula")
            for row in range(top, bottom + 1):
                for column in range(left, right + 1):
                    hits.add((cell[0], row, column))

    for cell, text, area in formulas(workbook):
        filled[cell] = area
        if cell in found:
            hit(cell)
            continue
        reads = references.read(text, cell)
        if reads.unknown:
            hit(cell)
        else:
            waiting.append((cell, reads.areas))
    # A chain usually runs one way through the sheet, so one pass in that direction ends it.
    for _ in range(_MAX_PASSES):
        left = []
        for cell, areas in waiting:
            if any(hits.touch(*area) for area in areas):
                hit(cell)
            else:
                left.append((cell, areas))
        if len(left) == len(waiting):
            break
        waiting = left[::-1]
    else:
        raise Unsupported("a long chain of formulas")
    return found, filled
