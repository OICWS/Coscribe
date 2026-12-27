"""Open a workbook with every text exactly as the file stores it, and say what such a text shows.

Excel stores a character that XML cannot hold as `_xHHHH_`, and an underscore that would start
such a sequence as `_x005F_`. openpyxl decodes neither when it reads a cell and encodes neither
when it saves, so the stored text is what a round trip keeps."""

from __future__ import annotations

import re
from types import FunctionType
from typing import Any, Literal

from .schema_order import write_in_schema_order

FormulaCaches = dict[str, dict[tuple[int, int], tuple[Any, Literal["missing", "unverified"]]]]

_ESCAPED = re.compile(r"_x([0-9A-Fa-f]{4})_")
_LOOKS_ESCAPED = re.compile(r"_(?=x[0-9A-Fa-f]{4}_)")
_SHEET = r"(?:'(?:[^']|'')+'|[^'!,()]+)!"
_CELL, _COLUMN, _ROW = r"\$?[A-Za-z]{1,3}\$?[0-9]+", r"\$?[A-Za-z]{1,3}", r"\$?[0-9]+"
# The settings openpyxl reads out of a sheet's reserved names, where the text is no formula.
_AREA = rf"{_SHEET}{_CELL}(?::{_CELL})?"
_TITLES = rf"{_SHEET}(?:{_COLUMN}:{_COLUMN}|{_ROW}:{_ROW})"
_READ_BY_OPENPYXL = {
    "Print_Area": re.compile(rf"{_AREA}(?:,{_AREA})*"),
    "Print_Titles": re.compile(rf"{_TITLES}(?:,{_TITLES})?"),
    # Excel writes it again from the sheet's filter.
    "_FilterDatabase": re.compile(".*", re.DOTALL),
}


def shown_text(stored: str) -> str:
    """What Excel shows for a stored text."""
    if "_x" not in stored:
        return stored
    text = _ESCAPED.sub(lambda found: chr(int(found[1], 16)), stored)
    # A character outside the basic plane is stored as two halves.
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def stored_text(shown: str) -> str:
    """How a text is stored so that Excel shows it as it is."""
    return _LOOKS_ESCAPED.sub("_x005F_", shown) if "_x" in shown else shown


def value_text(value: Any, formula: bool = False) -> str:
    """A cell's value in words: a formula as it is written, for only a text is stored with
    escapes, and one that fills a range with the range."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value if formula else shown_text(value)
    if hasattr(value, "ref") and hasattr(value, "t"):
        settings = {k: v for k, v in dict(value).items() if k not in ("t", "ref") and v}
        said = getattr(value, "text", None) or f"{value.t} {settings}"
        return f"{{{said}}} in {value.ref}"
    return str(value)


def open_workbook(
    source: Any,
    *,
    read_only: bool = False,
    data_only: bool = False,
    keep_vba: bool = False,
    keep_links: bool = True,
    formula_caches: FormulaCaches | None = None,
) -> Any:
    """`openpyxl.load_workbook` without three mistakes. It drops every `x005F_` from the shared
    texts, which makes another identifier of one that holds those characters. And it drops a
    sheet's reserved names it has no setting for, such as a print area worked out by a formula:
    these stay among the sheet's defined names, to be compared and saved. And it puts a link's
    address into the empty cell that holds it, where Excel shows nothing. It takes no `rich_text`:
    openpyxl's rich texts drop those characters too."""
    from openpyxl.cell.text import Text
    from openpyxl.reader import excel
    from openpyxl.worksheet._reader import FORMULA_TAG, VALUE_TAG
    from openpyxl.xml.constants import SHARED_STRINGS, SHEET_MAIN_NS
    from openpyxl.xml.functions import iterparse

    class SheetReader(excel.WorksheetReader):  # type: ignore[name-defined,misc]
        def __init__(self, ws: Any, *args: Any) -> None:
            super().__init__(ws, *args)
            if formula_caches is None:
                return
            parser = self.parser
            parse = parser.parse_cell
            saved = formula_caches.setdefault(ws.title, {})

            def both(element: Any) -> Any:
                column = parser.col_counter
                cell = parse(element)
                if element.find(FORMULA_TAG) is not None:
                    # Decode the saved result from the very same XML element with the
                    # original parser (including its number/date and shared-string rules).
                    # The second decode must not advance an omitted cell coordinate.
                    parser.col_counter = column
                    parser.data_only = True
                    try:
                        cached = parse(element)["value"]
                    finally:
                        parser.data_only = False
                        parser.col_counter = cell["column"]
                    if cached is None and element.get("t") == "str":
                        if element.find(VALUE_TAG) is not None:
                            cached = ""
                    saved[cell["row"], cell["column"]] = (
                        cached,
                        "missing" if cached is None else "unverified",
                    )
                return cell

            parser.parse_cell = both

        def bind_hyperlinks(self) -> None:
            # openpyxl puts a link's address into an empty cell, and nothing tells it from a text
            # afterwards.
            filled = {at for at, cell in self.ws._cells.items() if cell.value is not None}
            super().bind_hyperlinks()
            for at, cell in self.ws._cells.items():
                if cell.hyperlink and at not in filled:
                    cell._value, cell.data_type = None, "n"

    # openpyxl has no setting for the class that reads a sheet, and replacing it in the module would
    # reach a workbook that another thread opens.
    read_sheets: Any = FunctionType(
        excel.ExcelReader.read_worksheets.__code__, {**vars(excel), "WorksheetReader": SheetReader}
    )

    class Reader(excel.ExcelReader):
        package: Any
        parser: Any
        wb: Any

        def read_strings(self) -> None:
            table = self.package.find(SHARED_STRINGS)
            if table is None:
                return
            read: Any = Text.from_tree
            with self.archive.open(table.PartName[1:]) as stream:
                for _, node in iterparse(stream):
                    if node.tag == f"{{{SHEET_MAIN_NS}}}si":
                        self.shared_strings.append(read(node).content)
                        node.clear()

        def read_worksheets(self) -> None:
            read_sheets(self)
            read = []
            for name in self.parser.defined_names.definedName:
                known = _READ_BY_OPENPYXL.get(name.is_reserved)
                sheets, at = self.wb._sheets, name.localSheetId
                if name.is_reserved is None or at is None or not 0 <= int(at) < len(sheets):
                    read.append(name)
                elif known and known.fullmatch(name.value or ""):
                    read.append(name)
                elif hasattr(sheets[int(at)], "defined_names"):
                    sheets[int(at)].defined_names[name.name] = name
            self.parser.defined_names.definedName = read

    if formula_caches is not None and (read_only or data_only):
        raise ValueError("Formula caches require a full workbook with formulas.")
    reader = Reader(
        source,
        read_only=read_only,
        data_only=data_only,
        keep_vba=keep_vba,
        keep_links=keep_links,
    )
    # Before anything reads the workbook's fonts to compare them later.
    write_in_schema_order()
    reader.read()
    return reader.wb
