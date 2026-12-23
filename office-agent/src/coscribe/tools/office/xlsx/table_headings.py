"""Keep a table's column names and the formulas that use them in step with its headings.

The file stores each heading twice, in its cell and as the name of the table's column. A formula
such as `SUM(Sales[Actual])` goes by the second one."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote

from coscribe_xlsx import describe

from .text_addresses import (
    HYPERLINK,
    INDIRECT,
    READERS,
    Address,
    by_name,
    folded,
    makes_a_table,
    makes_brackets,
    plain,
    resolved,
    spells,
    text_addresses,
    with_names,
)

# A table name can begin with a backslash.
_TABLE = r"(?:[^\W\d]|\\)[\w.?\\]*"
_REFERENCES = re.compile(
    rf""" "(?:[^"]|"")*" | '(?:[^']|'')*'!
        | (?P<table>{_TABLE})?
          \[(?P<body>(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*)\]
          # Not another file, as in `[1]Sales!A1`.
          (?![^\s'"(),;:+\-*/^&=<>\[\]]*!) """,
    re.VERBOSE,
)
_INNER = re.compile(r"\[((?:[^\[\]']|'.)*)\]")
# A text such as `Sales[`, which a formula completes.
_BEGUN = re.compile(rf"({_TABLE})\[")
_FROM_PARTS = (
    "{} puts a column name together from parts, so it cannot follow a new heading. Change that "
    "formula first"
)
# (sheet, field, address), as in the comparison of the saved file.
Key = tuple[str, str, str]


def _headings(table: Any, sheet: Any, written: set[str]) -> dict[str, str]:
    """The new name of each column by its old one, where a written heading differs."""
    from openpyxl.utils import get_column_letter, range_boundaries

    left, top, _, _ = (int(edge or 0) for edge in range_boundaries(table.ref))
    names = [column.name for column in table.tableColumns]
    for i, name in enumerate(names):
        address = f"{get_column_letter(left + i)}{top}"
        if address not in written:
            continue
        cell = sheet[address]
        if cell.value in (None, "") or cell.data_type not in ("s", "n"):
            raise ValueError(
                f"{sheet.title}!{address} is a heading of the table {table.displayName}; a heading "
                "is a text that is not empty, and no formula or date"
            )
        # Excel repairs a table with a number for a heading.
        cell.value, cell.data_type = str(cell.value), "s"
        text = cell.value.replace("\r\n", "\n").replace("\n", "_x000a_")
        if text != name:
            names[i] = text
    folded = [name.casefold() for name in names]
    if twice := next((n for n in names if folded.count(n.casefold()) > 1), None):
        raise ValueError(
            f"The table {table.displayName} on {sheet.title} would have two columns {twice!r}; "
            "its headings must differ"
        )
    old = [column.name for column in table.tableColumns]
    return {was: now for was, now in zip(old, names, strict=True) if was != now}


def _hides(place: Address, tables: Mapping[str, Mapping[str, str]]) -> bool:
    """Whether the brackets can come from a function, as in `"Sales"&CHAR(91)&"Actual"`."""
    if not place.foreign:
        return False
    parts = [plain(part) for part in place.parts]
    names = {*tables, *(old for columns in tables.values() for old in columns)}
    return any(
        spells(parts, name) or any(part.strip("#[]") == name for part in parts) for name in names
    )


def _renamed(
    formula: str, tables: Mapping[str, Mapping[str, str]], owner: str = "", elsewhere: bool = False
) -> str:
    """`owner` is the table the formula is in, which `[@Actual]` there does not name. `elsewhere`
    says that no INDIRECT in it reads a renamed column."""

    def column(text: str, names: Mapping[str, str]) -> str:
        at = "@" if text.startswith("@") else ""
        name = re.sub(r"'(.)", r"\1", text.removeprefix("@"))
        new = None if text.startswith("#") else names.get(name.casefold())
        return text if new is None else at + re.sub(r"([\[\]#'@])", r"'\1", new)

    if makes_brackets(formula) and not elsewhere:
        raise ValueError(_FROM_PARTS.format(formula))
    places = text_addresses(formula) if '"' in formula and not elsewhere else {}

    def change(match: re.Match[str]) -> str:
        if match["body"] is None:
            if not (place := places.get(match.start())):
                return match[0]
            text = match[0][1:-1].replace('""', '"')
            part = _BEGUN.match(text.removeprefix("#"))
            whole = part and text.endswith("]") and text.count("[") == text.count("]")
            other = part and not place.led and part[1].casefold() not in tables
            # With `!` the bracket is around the name of another file.
            outside = "!" in re.sub(r"\[[^\[\]]*\]?", "", text)
            split = place.joined or place.changed or not whole
            if ("[" in text and not outside and not other and split) or _hides(place, tables):
                raise ValueError(_FROM_PARTS.format(formula))
            text = _renamed(text, tables)
            return '"' + text.replace('"', '""') + '"'
        if formula[: match.start()].endswith("!"):
            return match[0]  # A table is qualified only when it is in another file.
        names = tables.get((match["table"] or owner).casefold())
        if not names:
            return match[0]
        body = match["body"]
        if "[" in re.sub(r"'.", "", body):
            body = _INNER.sub(lambda m: f"[{column(m[1], names)}]", body)
        else:
            body = column(body, names)
        return f"{match['table'] or ''}[{body}]"

    return _REFERENCES.sub(change, formula)


@dataclass
class _Rule:
    """One formula of a conditional format, which openpyxl keeps in a list."""

    formulas: list[str]
    at: int

    @property
    def text(self) -> str:
        return self.formulas[self.at]

    @text.setter
    def text(self, new: str) -> None:
        self.formulas[self.at] = new


@dataclass
class _Link:
    """A place in this workbook that a cell leads to, written as in a web address."""

    link: Any

    @property
    def text(self) -> str:
        return unquote(self.link.target)

    @text.setter
    def text(self, new: str) -> None:
        self.link.target = quote(new, safe="#!'(),:$")


def _reads_elsewhere(
    workbook: Any, key: Key, formula: str, tables: Mapping[str, Mapping[str, str]]
) -> bool:
    """Whether each INDIRECT has an address that can be worked out, and none is a renamed column."""
    if not INDIRECT.search(formula) or HYPERLINK.search(formula):
        return False

    def read(title: str, address: str) -> str | None:
        # Outside a cell, A1 without $ is another cell at each place that uses the formula.
        if key[1] != "cell" and address.count("$") < 2:
            return None
        sheet = next(
            (s for s in workbook.worksheets if s.title.casefold() == (title or key[0]).casefold()),
            None,
        )
        cell = sheet and sheet._cells.get(coordinate_to_tuple(address.replace("$", "").upper()))
        if sheet is None:
            return None
        if cell is None or cell.value is None:
            return ""
        known = cell.data_type == "s" or (cell.data_type == "n" and isinstance(cell.value, int))
        return str(cell.value) if known else None

    from openpyxl.utils.cell import coordinate_to_tuple

    addresses = resolved(formula, read)
    if addresses is None:
        return False
    shown = {place.text for place in text_addresses(formula).values()}
    moved = [address for address in addresses if _renamed(address, tables) != address]
    if hidden := [address for address in moved if address not in shown]:
        raise ValueError(
            f"{formula} has the address {hidden[0]!r} from cells or parts, so it cannot follow a "
            "new heading. Change that formula first"
        )
    return not moved


def _refuse_addresses_in_names(
    formula: str, full: str, tables: Mapping[str, Mapping[str, str]]
) -> None:
    """`full` is the formula with what its names stand for in their place."""
    _renamed(full, tables)
    shown = {place.text for place in text_addresses(formula).values()}
    for place in text_addresses(full).values():
        if place.text not in shown and _renamed(place.text, tables) != place.text:
            raise ValueError(
                f"{formula} takes the address {place.text!r} from a name, where it cannot follow "
                "a new heading. Change that name first"
            )


def _refuse_addresses_in_cells(
    workbook: Any, tables: Mapping[str, Any], new: set[tuple[str, str]], reader: str
) -> None:
    """A text such as `Sales[Actual]` in a cell, which `INDIRECT(A9)` reads as an address, or the
    end of one, such as `[Actual]` for `INDIRECT(A9&B9)`."""
    for sheet in workbook.worksheets:
        for cell in sheet._cells.values():
            if cell.data_type != "s" or (sheet.title, cell.coordinate) in new:
                continue
            begin, bracket, rest = str(cell.value).partition("[")
            whole = [
                table + bracket + rest
                for table in tables
                if bracket and folded(table).endswith(folded(begin))
            ]
            if (not bracket and "]" in begin) or any(
                text.count("[") > text.count("]") or _renamed(text, tables) != text
                for text in whole
            ):
                raise ValueError(
                    f"{sheet.title}!{cell.coordinate} holds {cell.value!r}, which the INDIRECT in "
                    f"{reader} may read as an address. It cannot follow a new heading, so write "
                    "both in one call, or change one of them first"
                )


def _rules(sheet: Any) -> Iterator[tuple[Key, Any, str]]:
    for rule in sheet.data_validations.dataValidation:
        for attribute in ("formula1", "formula2"):
            yield (sheet.title, "validation", str(rule.sqref)), rule, attribute
    for area in sheet.conditional_formatting:
        for number, rule in enumerate(area.rules, 1):
            key = (sheet.title, "rule", f"{area.sqref} #{number}")
            for at in range(len(rule.formula or [])):
                yield key, _Rule(rule.formula, at), "text"
            for scale in (rule.colorScale, rule.dataBar, rule.iconSet):
                for point in scale.cfvo if scale else ():
                    if point.type == "formula":
                        yield key, point, "val"


def _formulas(workbook: Any) -> Iterator[tuple[Key, Any, str]]:
    """Each object that holds a formula, with its field in the comparison and its attribute."""
    for name, defined in workbook.defined_names.items():
        yield ("", "name", name), defined, "attr_text"
    for sheet in workbook.worksheets:
        title = sheet.title
        for name, defined in sheet.defined_names.items():
            yield (title, "name", name), defined, "attr_text"
        for cell in sheet._cells.values():
            if link := cell.hyperlink:
                key = (title, "link", cell.coordinate)
                if link.location and not link.target:  # With a target it is in another file.
                    yield key, link, "location"
                elif (link.target or "").startswith("#"):
                    yield key, _Link(link), "text"
            if cell.data_type == "f":
                whole = isinstance(cell.value, str)
                holder = cell if whole else cell.value
                if whole or hasattr(holder, "text"):
                    yield (title, "cell", cell.coordinate), holder, "value" if whole else "text"
        yield from _rules(sheet)
        for table in sheet.tables.values():
            for column in table.tableColumns:
                for part in (column.calculatedColumnFormula, column.totalsRowFormula):
                    if part is not None:
                        yield (title, "table format", table.displayName), part, "attr_text"


def _rename_columns(
    workbook: Any, written: Mapping[str, Iterable[str]]
) -> tuple[dict[str, dict[str, str]], set[Key]]:
    """The new column names of each table whose headings are in `written`, now in the tables."""
    tables: dict[str, dict[str, str]] = {}
    changed: set[Key] = set()
    for title, addresses in written.items():
        sheet = workbook[title]
        cells = set(addresses) if sheet.tables else set()
        for table in sheet.tables.values():
            if table.headerRowCount == 0 or not (names := _headings(table, sheet, cells)):
                continue
            tables[table.displayName.casefold()] = {k.casefold(): v for k, v in names.items()}
            changed |= {(title, kind, table.displayName) for kind in ("table", "table format")}
            for column in table.tableColumns:
                column.name = names.get(column.name, column.name)
    return tables, changed


def follow_headings(workbook: Any, written: Mapping[str, Iterable[str]]) -> set[Key]:
    """Rename the columns of the tables whose headings are in `written`, and the columns in every
    formula that was there before. Returns the fields this changes beside the written cells."""
    from openpyxl.worksheet.cell_range import CellRange

    tables, changed = _rename_columns(workbook, written)
    if not tables:
        return changed

    def owner(key: Key) -> str:
        if key[1] != "cell":
            return key[2] if key[1] == "table format" else ""
        for table in workbook[key[0]].tables.values():
            if table.displayName.casefold() in tables and key[2] in CellRange(table.ref):
                return str(table.displayName)
        return ""

    names = by_name(
        (key[2], holder.attr_text) for key, holder, _ in _formulas(workbook) if key[1] == "name"
    )
    new = {(title, address) for title, addresses in written.items() for address in addresses}
    reader = ""
    for key, holder, attribute in _formulas(workbook):
        text = getattr(holder, attribute)
        # A formula of this call already uses the headings as they will be.
        if not isinstance(text, str) or (key[1] == "cell" and (key[0], key[2]) in new):
            continue
        try:
            full = with_names(text, names) if READERS.search(text) else text
            # A name reads A1 without $ from another place than the cell that uses it.
            at = key if full == text else (key[0], "name", key[2])
            elsewhere = _reads_elsewhere(workbook, at, full, tables)
            # The calculator finds no table for an INDIRECT, so a result in a cell shows nothing.
            if not elsewhere and makes_a_table(full):
                raise ValueError(_FROM_PARTS.format(text))
            if full != text and not elsewhere:
                _refuse_addresses_in_names(text, full, tables)
            now = _renamed(text, tables, owner(key) if "[" in text else "", elsewhere)
        except ValueError as exc:
            raise ValueError(f"{describe(key)}: {exc}") from None
        if INDIRECT.search(text) and not elsewhere and not reader:
            reader = describe(key)
        if now != text:
            setattr(holder, attribute, now)
            changed.add(key)
    if reader:
        _refuse_addresses_in_cells(workbook, tables, new, reader)
    return changed
