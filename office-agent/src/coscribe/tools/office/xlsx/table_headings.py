"""Keep a table's column names and the formulas that use them in step with its headings.

The file stores each heading twice, in its cell and as the name of the table's column. A formula
such as `SUM(Sales[Actual])` goes by the second one."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote

from coscribe_xlsx import describe

from .text_addresses import (
    Address,
    Held,
    Texts,
    cells_read,
    refuse_unknown,
    with_text,
)

# A table name can begin with a backslash.
_TABLE = r"(?:[^\W\d]|\\)[\w.?\\]*"
_REFERENCES = re.compile(
    rf""" "(?:[^"]|"")*" | '(?:[^']|'')*'!
        | (?P<table>{_TABLE})?
          \[(?P<body>(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*)\]
          # Not another file, as in `[1]Sales!A1` or `[1]Jan:Mar!A1`.
          (?!(?:[^\s'"(),;:+\-*/^&=<>\[\]]+:)?[^\s'"(),;:+\-*/^&=<>\[\]]*!) """,
    re.VERBOSE,
)
_INNER = re.compile(r"\[((?:[^\[\]']|'.)*)\]")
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


def _renamed(formula: str, tables: Mapping[str, Mapping[str, str]], owner: str = "") -> str:
    """`owner` is the table the formula is in, which `[@Actual]` there does not name."""

    def column(text: str, names: Mapping[str, str]) -> str:
        at = "@" if text.startswith("@") else ""
        name = re.sub(r"'(.)", r"\1", text.removeprefix("@"))
        new = None if text.startswith("#") else names.get(name.casefold())
        return text if new is None else at + re.sub(r"([\[\]#'@])", r"'\1", new)

    def change(match: re.Match[str]) -> str:
        if match["body"] is None:
            return match[0]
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

    new = _REFERENCES.sub(change, formula)
    return with_text(new, lambda text: _renamed(text, tables)) if '"' in new else new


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


class _Cells:
    """The cells that a formula can take an address from. One that this call writes counts as an
    empty text: it has the headings as they will be."""

    def __init__(self, workbook: Any, new: set[tuple[str, str]]) -> None:
        self._sheets = {sheet.title.casefold(): sheet for sheet in workbook.worksheets}
        self._new = new
        self._texts: dict[str, Texts] = {}

    def of(self, key: Key) -> Callable[[Address], Held]:
        """A reader for the formula at `key`."""

        def held(address: Address) -> Held:
            if key[1] == "table format":
                return []  # The cells of the table have this formula too.
            sheet = self._sheets.get((address.sheet or key[0]).casefold())
            if sheet is None:
                return None
            if sheet.title not in self._texts:
                self._texts[sheet.title] = self._read(sheet)
            areas = "" if key[1] == "name" else key[2].partition(" #")[0]
            return cells_read(address, areas, sheet.title, self._texts[sheet.title])

        return held

    def _read(self, sheet: Any) -> Texts:
        cells = {at: cell for at, cell in sheet._cells.items() if cell.value is not None}
        made = [cell.value for cell in cells.values() if cell.data_type == "f"]
        texts = {
            at: None if cell.data_type == "f" else str(cell.value) for at, cell in cells.items()
        }
        for at, cell in cells.items():
            if (sheet.title, cell.coordinate) in self._new:
                texts[at] = ""
        return Texts(texts, [value.ref for value in made if hasattr(value, "ref")])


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

    new = {(title, address) for title, addresses in written.items() for address in addresses}

    def moved(text: str) -> bool:
        return _renamed(text, tables) != text

    cells = _Cells(workbook, new)
    for key, holder, attribute in _formulas(workbook):
        text = getattr(holder, attribute)
        # A formula of this call already uses the headings as they will be.
        if not isinstance(text, str) or (key[1] == "cell" and (key[0], key[2]) in new):
            continue
        try:
            refuse_unknown(text, cells.of(key), moved)
            now = _renamed(text, tables, owner(key) if "[" in text else "")
        except ValueError as exc:
            raise ValueError(f"{describe(key)}: {exc}") from None
        if now != text:
            setattr(holder, attribute, now)
            changed.add(key)
    return changed
