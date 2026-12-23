"""Random formulas whose INDIRECT always reads the sheet or table that changes. Only one plain text
is followed. Every other form is refused, however it comes to the address."""

import random
import re
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table

from coscribe.tools.office.xlsx.sheet_names import (
    Sheets,
    refuse_built_addresses,
    rename,
    tables_on,
    users_of,
)
from coscribe.tools.office.xlsx.table_headings import follow_headings


class _Search:
    """Builds expressions that have a given text, from texts, cells, names and functions."""

    def __init__(self, seed: int) -> None:
        self._random = random.Random(seed)
        self.cells: dict[str, str] = {}
        self.names: dict[str, str] = {}

    def _piece(self, text: str) -> str:
        chance = self._random.random()
        if text and chance < 0.6:
            row = len(self.cells) + 1
            self.cells[f"Q{row}"] = text
            return f"Summary!$Q${row}" if chance < 0.35 else f"Summary!Q{row}"
        return f"CHAR({ord(text)})" if len(text) == 1 and chance < 0.8 else f'"{text}"'

    def make(self, text: str, depth: int) -> str:
        if not depth or not text or self._random.random() < 0.15:
            return self._piece(text)

        def part(inner: str) -> str:
            return self.make(inner, depth - 1)

        at = self._random.randrange(len(text))
        end = self._random.randrange(at, len(text)) + 1
        before, after = text[:at], text[at:]
        kinds = {
            "&": lambda: f"{part(before)}&{part(after)}",
            "CONCAT": lambda: f"CONCAT({part(before)},{part(after)})",
            "TEXTJOIN": lambda: f'TEXTJOIN("",TRUE,{part(before)},{part(after)})',
            "IF": lambda: f'IF(TRUE,{part(text)},"zz")',
            "CHOOSE": lambda: f'CHOOSE(2,"zz",{part(text)})',
            "IFERROR": lambda: f"IFERROR({part(text)},0)",
            "LOWER": lambda: f"LOWER({part(text)})",
            "TRIM": lambda: f"TRIM({part(f' {text} ')})" if text == text.strip() else part(text),
            "()": lambda: f"({part(text)})",
            "MID": lambda: f"MID({part('x' + text)},2,99)",
            "LEFT": lambda: f"LEFT({part(text + 'zz')},{len(text)})",
            "REPLACE": lambda: f"REPLACE({part('x' + text[1:])},1,1,{self._piece(text[0])})",
            "SUBSTITUTE": lambda: (
                f"SUBSTITUTE({part(before + '~' + text[end:])},{self._piece('~')},"
                f"{self._piece(text[at:end])})"
                if "~" not in text
                else part(text)
            ),
            "name": lambda: self._named(part(text)),
        }
        return kinds[self._random.choice(list(kinds))]()

    def _named(self, formula: str) -> str:
        name = f"Stored{len(self.names)}x"
        self.names[name] = formula
        return name


def _workbook(search: _Search, formula: str, path: Path) -> Any:
    book = Workbook()
    book.active.title = "Archive"
    summary, plan = book.create_sheet("Summary"), book.create_sheet("Plan")
    for row in (["Item", "Budget", "Actual"], ["a", 60, 10]):
        plan.append(row)
    plan.add_table(Table(displayName="Plan1", ref="A1:C2"))
    for address, text in search.cells.items():
        summary[address] = text
    for name, text in {**search.names, "Far": formula}.items():
        book.defined_names[name] = DefinedName(name, attr_text=text)
    book.save(path)
    return load_workbook(path)  # A table has its column names only in a saved file.


def _entries(book: Any, path: Path) -> dict[str, bytes]:
    book.save(path)
    with ZipFile(path) as package:
        return {name: package.read(name) for name in package.namelist()}


@pytest.mark.parametrize("change", ["sheet", "table", "heading"])
def test_no_way_to_an_address_is_missed(tmp_path: Path, change: str) -> None:
    targets = {"sheet": ["Archive!B2"], "table": ["Plan1[Actual]", "Plan1"]}
    path = tmp_path / "book.xlsx"
    followed = 0
    for seed in range(150):
        search = _Search(seed)
        text = random.Random(seed).choice(targets.get(change, ["Plan1[Actual]"]))
        argument = search.make(text, seed % 5)
        formula = f"SUM(INDIRECT({argument}))"
        book = _workbook(search, formula, path)
        noticed = False
        try:
            if change == "heading":
                book["Plan"]["B1"], book["Plan"]["C1"] = "Actual", "Budget"
                follow_headings(book, {"Plan": ["B1", "C1"]})
                noticed = "Plan1[Budget]" in book.defined_names["Far"].attr_text
            elif change == "sheet":
                entries, sheets = _entries(book, path), Sheets(names={"Archive": "Old"})
                rename(entries, sheets.moved)
                noticed = b"Old!" in entries["xl/workbook.xml"]
                refuse_built_addresses(entries, sheets)
            else:
                sheets = Sheets(names={name: name for name in book.sheetnames})
                sheets.tables = tables_on(_entries(book, path), ["Plan"])
                sheets.names["Plan"] = "\ue0001"
                del book["Plan"]
                entries = _entries(book, path)
                noticed = bool(users_of(entries, sheets))
                refuse_built_addresses(entries, sheets)
        except ValueError:
            assert not re.fullmatch(r'"[^"]*"', argument), (seed, formula)
            continue
        assert noticed, (seed, formula, search.cells, search.names)
        assert re.fullmatch(r'"[^"]*"', argument), (seed, formula)
        followed += 1
    assert followed
