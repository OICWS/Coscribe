"""The addresses that INDIRECT and HYPERLINK read as text.

One plain text, or one cell that holds it, can be read and followed. Whatever a formula builds while
it runs is not worked out: it has no end of forms, and one that is missed leaves a wrong reference
in the file (decision 0095)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from openpyxl.worksheet.cell_range import CellRange

_NAME = r"""[^\s'"!(),;:+\-*/^&=<>{}\[\]%@\#]+"""
PARTS = re.compile(
    rf""" (?P<text>"(?:[^"]|"")*")
        | (?P<quoted>'(?:[^']|'')*')!
        | \#[A-Z/0]+[!?]?
        # A structured reference, or another file with the sheet or the range of sheets it names.
        | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\](?:{_NAME}(?::{_NAME})?!)?
        | (?P<plain>{_NAME}(?::{_NAME})?)! """,
    re.VERBOSE,
)
# Excel keeps a space before the bracket.
INDIRECT = re.compile(r"\bINDIRECT\s*\(", re.IGNORECASE)
_TOKENS = re.compile(
    r""" "(?:[^"]|"")*" | '(?:[^']|'')*' | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\]
        | (?P<open>(?P<call>[\w.]*)\s*[({]) | (?P<close>[)}]) | (?P<next>,)
        # The function itself, handed to another one such as MAP.
        | (?P<itself>\b(?:_xleta\.)?(?:INDIRECT|HYPERLINK)\b(?!\s*[!\[])) """,
    re.VERBOSE | re.IGNORECASE,
)
_TEXT = re.compile(r'"((?:[^"]|"")*)"')
_CELL = re.compile(
    r"(?:(?P<sheet>'(?:[^']|'')+'|[^\W\d][\w.]*)!)?"
    r"(?P<cell>\$?(?P<column>[A-Za-z]{1,3})\$?(?P<row>[1-9][0-9]{0,6}))"
)
# A link that begins with this text leads out of the workbook.
_OUTSIDE = re.compile(
    r"""(?:CONCAT(?:ENATE)?\s*\(\s*)?"\s*(?:https?|ftp|mailto|tel):""", re.IGNORECASE
)
# `C:\Reports\[Book.xlsx]Sales!A1` or `Book.xlsx!Plan1[Actual]`: the file can be this workbook.
_IN_FILE = re.compile(r"[^!]*(?:\[[^!]*\][^!]*|\.xl\w*'?)!", re.IGNORECASE)
# What a link opens in a file: `Book.xlsx#Sales!A1`.
_LINK_IN_FILE = re.compile(r"[^#]+\.xl\w*#(?P<rest>.*)", re.IGNORECASE | re.DOTALL)
_NAMES = re.compile(
    r""" "(?:[^"]|"")*" | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\](?:[\w.]*(?::[\w.]+)?![\w.\\?]*)?
        | (?P<of>(?:'(?:[^']|'')*'|[^\W\d][\w.]*)!)?(?P<name>[\w.\\?]+)(?!\s*\(|[!\w.\\?])
        | '(?:[^']|'')*' """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class Address:
    """What INDIRECT or HYPERLINK reads: `text`, or what `cell` holds. With neither, the formula
    builds it."""

    start: int = 0
    link: bool = False
    text: str | None = None
    sheet: str = ""
    cell: str = ""


@dataclass
class Texts:
    """The text of each cell of a sheet by its row and column, None where the cell has a formula."""

    by_cell: dict[tuple[int, int], str | None]
    # The range each array formula or data table fills, as far as the file knows it.
    filled: list[str]


# The cells an address can come from, each with its text. None where they are not known.
Held = list[tuple[str, str | None]] | None


def addresses(formula: str) -> Iterator[Address]:
    depth = 0
    # The calls whose first argument is still open: depth, start of the argument, HYPERLINK or not.
    calls: list[tuple[int, int, bool]] = []
    for token in _TOKENS.finditer(formula):
        if token["itself"]:
            yield Address()
        elif token["open"]:
            depth += 1
            call = (token["call"] or "").upper().rpartition(".")[2]
            if call in ("INDIRECT", "HYPERLINK"):
                calls.append((depth, token.end(), call == "HYPERLINK"))
        elif token["next"] or token["close"]:
            if calls and calls[-1][0] == depth:
                _, start, link = calls.pop()
                if found := _address(formula, start, token.start(), link):
                    yield found
            depth -= bool(token["close"])


def _address(formula: str, start: int, end: int, link: bool) -> Address | None:
    argument = formula[start:end].strip()
    start = formula.index(argument, start)
    if text := _TEXT.fullmatch(argument):
        return Address(start, link, text[1].replace('""', '"'))
    if link and _OUTSIDE.match(argument):
        return None
    if (cell := _CELL.fullmatch(argument)) and _on_a_sheet(cell):
        sheet = cell["sheet"] or ""
        sheet = sheet[1:-1].replace("''", "'") if sheet.startswith("'") else sheet
        return Address(start, link, None, sheet, cell["cell"].upper())
    return Address(start, link)


def _on_a_sheet(cell: re.Match[str]) -> bool:
    """Past the last row or column of a sheet, `A1048577` and `XFE1` are defined names."""
    from openpyxl.utils import column_index_from_string

    column = column_index_from_string(cell["column"].upper())
    return column <= 16384 and int(cell["row"]) <= 1048576


def texts_at(formula: str) -> dict[int, str]:
    """The plain texts that are an address in this workbook, by where they start."""
    found = (address for address in addresses(formula) if address.text is not None)
    return {a.start: a.text or "" for a in found if not a.link or (a.text or "")[:1] == "#"}


def with_text(formula: str, new: Callable[[str], str]) -> str:
    """The formula with each of these texts as `new` gives it."""
    for start, text in sorted(texts_at(formula).items(), reverse=True):
        mark = "#" if text.startswith("#") else ""
        changed = mark + new(text.removeprefix("#"))
        old = _TEXT.match(formula, start)
        if old and changed != text:
            formula = (
                formula[:start] + '"' + changed.replace('"', '""') + '"' + formula[old.end() :]
            )
    return formula


def cells_read(address: Address, areas: str, sheet: str, texts: Texts) -> Held:
    """The cells that hold the address for a formula used in all of `areas`, each with its text.
    None where the areas are not known and the address moves with them."""
    from openpyxl.utils.cell import coordinate_to_tuple
    from openpyxl.worksheet.cell_range import CellRange, MultiCellRange

    row, column = coordinate_to_tuple(address.cell.replace("$", ""))
    high = wide = 0
    if areas:
        ranges = MultiCellRange(areas).ranges
        high = max(r.max_row for r in ranges) - min(r.min_row for r in ranges)
        wide = max(r.max_col for r in ranges) - min(r.min_col for r in ranges)
    elif address.cell.count("$") < 2:
        return None
    high = 0 if re.search(r"\$\d", address.cell) else high
    wide = 0 if address.cell.startswith("$") else wide
    box = CellRange(
        min_row=max(row - high, 1),
        max_row=min(row + high, 1048576),
        min_col=max(column - wide, 1),
        max_col=min(column + wide, 16384),
    )
    held = [(f"{sheet}!{_name(at)}", texts.by_cell[at]) for at in _within(box, texts)]
    return held + [(f"{sheet}!{_name(at)}", None) for at in _results(box, texts)]


def _name(at: tuple[int, int]) -> str:
    from openpyxl.utils import get_column_letter

    return f"{get_column_letter(at[1])}{at[0]}"


def _count(box: CellRange) -> int:
    return int((box.max_row - box.min_row + 1) * (box.max_col - box.min_col + 1))


def _within(box: CellRange, texts: Texts) -> list[tuple[int, int]]:
    if _count(box) == 1:
        at = (box.min_row, box.min_col)
        return [at] if at in texts.by_cell else []
    return [
        at
        for at in texts.by_cell
        if box.min_row <= at[0] <= box.max_row and box.min_col <= at[1] <= box.max_col
    ]


def _results(box: CellRange, texts: Texts) -> Iterator[tuple[int, int]]:
    """The first cell of the box that each array formula can reach. Its result can grow down and to
    the right into cells that are empty in the file."""
    from openpyxl.worksheet.cell_range import CellRange

    for area in map(CellRange, texts.filled):
        top, left = max(box.min_row, area.min_row), max(box.min_col, area.min_col)
        if top > box.max_row or left > box.max_col:
            continue
        part = CellRange(min_row=top, min_col=left, max_row=box.max_row, max_col=box.max_col)
        found = _within(part, texts)
        own = [at for at in found if at[0] > area.max_row or at[1] > area.max_col]
        if len(own) < _count(part):
            yield top, left


def _misses(address: Address, text: str, moved: Callable[[str], bool]) -> str:
    """Why this text would lead to another place after the change, or an empty text."""
    if _IN_FILE.match(text):
        return "names a file, which can be this workbook. Write the address without the file"
    inside = text
    if address.link:
        behind = _LINK_IN_FILE.match(text)
        inside = behind["rest"] if behind else text[1:] if text.startswith("#") else ""
    return "does not follow this change, so change it or the formula" if moved(inside) else ""


def refuse_unknown(
    formula: str,
    held: Callable[[Address], Held],
    moved: Callable[[str], bool],
) -> None:
    """Refuse an address that the formula builds, and one in a cell that the change moves. `held`
    gives the cells an address can come from."""
    for address in addresses(formula):
        if address.text is not None:
            followed = not address.link or address.text.startswith("#")  # See `with_text`.
            if why := _misses(address, address.text, (lambda _: False) if followed else moved):
                raise ValueError(f"{formula} reads {address.text!r}. That text {why} first")
            continue
        cells = held(address) if address.cell else None
        if cells is None and address.cell and address.cell.count("$") < 2:
            raise ValueError(
                f"{formula} takes its address from another cell at each place of use, so it cannot "
                "follow this change. Put $ before the column and the row of that cell first"
            )
        if cells is None:
            raise ValueError(
                f"{formula} builds the address it reads, so it cannot follow this change. Write "
                "that address as one text or in one cell first, or change the formula"
            )
        for where, text in cells:
            if text is None:
                raise ValueError(
                    f"{formula} reads its address from {where}, where a formula builds it, so it "
                    "cannot follow this change. Write that address as a text first"
                )
            if why := _misses(address, text, moved):
                raise ValueError(
                    f"{formula} reads its address from {where}, which holds {text!r}. That text "
                    f"{why} first"
                )


def tables_in(formula: str) -> set[str]:
    """The names in the formula that can be tables. One behind `!` belongs to a sheet or a file."""
    found = _NAMES.finditer(formula)
    return {match["name"].casefold() for match in found if match["name"] and not match["of"]}
