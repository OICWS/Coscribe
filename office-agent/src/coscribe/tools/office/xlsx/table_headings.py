"""Keep a table's column names and the formulas that use them in step with its headings.

The file stores each heading twice, in its cell and as the name of the table's column. A formula
such as `SUM(Sales[Actual])` goes by the second one."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from coscribe_xlsx import describe

from .sheet_names import text_addresses

_REFERENCES = re.compile(
    r""" "(?:[^"]|"")*" | '(?:[^']|'')*'!
        | (?P<table>[^\W\d][\w.\\]*)?
          \[(?P<body>(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*)\]
          # Not another file, as in `[1]Sales!A1`.
          (?![^\s'"(),;:+\-*/^&=<>\[\]]*!) """,
    re.VERBOSE,
)
_INNER = re.compile(r"\[((?:[^\[\]']|'.)*)\]")
# A text such as `Sales[`, which a formula completes.
_BEGUN = re.compile(r"([^\W\d][\w.\\]*)\[")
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

    places = text_addresses(formula) if '"' in formula else set()

    def change(match: re.Match[str]) -> str:
        if match["body"] is None:
            if match.start() not in places:
                return match[0]
            text = match[0][1:-1].replace('""', '"')
            part = _BEGUN.search(text)
            whole = text.count("[") <= text.count("]")
            if part and not whole and part[1].casefold() in tables:
                raise ValueError(
                    f"{formula} puts a column name of the table {part[1]} together from parts, "
                    "so it cannot follow a new heading. Change that formula first"
                )
            text = _renamed(text, tables)
            return '"' + text.replace('"', '""') + '"'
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


def _formulas(workbook: Any) -> Iterator[tuple[Key, Any, str]]:
    """Each object that holds a formula, with its field in the comparison and its attribute."""
    for name, defined in workbook.defined_names.items():
        yield ("", "name", name), defined, "attr_text"
    for sheet in workbook.worksheets:
        title = sheet.title
        for name, defined in sheet.defined_names.items():
            yield (title, "name", name), defined, "attr_text"
        for cell in sheet._cells.values():
            if cell.data_type == "f":
                whole = isinstance(cell.value, str)
                holder = cell if whole else cell.value
                if whole or hasattr(holder, "text"):
                    yield (title, "cell", cell.coordinate), holder, "value" if whole else "text"
        for rule in sheet.data_validations.dataValidation:
            for attribute in ("formula1", "formula2"):
                yield (title, "validation", str(rule.sqref)), rule, attribute
        for table in sheet.tables.values():
            for column in table.tableColumns:
                for part in (column.calculatedColumnFormula, column.totalsRowFormula):
                    if part is not None:
                        yield (title, "table format", table.displayName), part, "attr_text"


def follow_headings(workbook: Any, written: Mapping[str, Iterable[str]]) -> set[Key]:
    """Rename the columns of the tables whose headings are in `written`, and the columns in every
    formula that was there before. Returns the fields this changes beside the written cells."""
    from openpyxl.worksheet.cell_range import CellRange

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
    for key, holder, attribute in _formulas(workbook):
        text = getattr(holder, attribute)
        # A formula of this call already uses the headings as they will be.
        if not isinstance(text, str) or (key[1] == "cell" and (key[0], key[2]) in new):
            continue
        try:
            now = _renamed(text, tables, owner(key) if "[" in text else "")
        except ValueError as exc:
            raise ValueError(f"{describe(key)}: {exc}") from None
        if now != text:
            setattr(holder, attribute, now)
            changed.add(key)
    return changed
