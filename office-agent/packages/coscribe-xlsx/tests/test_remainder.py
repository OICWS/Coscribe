"""What no typed field covers is still compared, by content and not by how it was written."""

from __future__ import annotations

import re
from io import BytesIO
from zipfile import ZipFile

import pytest
from coscribe_xlsx import Differences, Scope, compare_fields
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

SHEET = "xl/worksheets/sheet1.xml"


def _book() -> Workbook:
    book = Workbook()
    book.active.title = "Sales"
    book.active["B2"] = 3
    book.create_sheet("Archive")["A1"] = "x"
    return book


def _bytes(book: Workbook) -> bytes:
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _edit(data: bytes, part: str, old: str, new: str) -> bytes:
    out = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(out, "w") as target:
        for name in source.namelist():
            content = source.read(name)
            if name == part:
                text = re.sub(old, new, content.decode(), count=1)
                assert text != content.decode()
                content = text.encode()
            target.writestr(name, content)
    return out.getvalue()


def _report(before: bytes, after: bytes, *cells: str) -> Differences:
    old, new, _ = compare_fields(before, after)
    scope = Scope(old)
    for cell in cells:
        assert scope.request_cell("Sales", cell, "value")
    return scope.differences(new)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # Each pair says the same thing twice.
        (r"<sheetView ", '<sheetView showZeros="true" zoomScale="100" '),
        (r"</sheetData>", '</sheetData><printOptions gridLines="0"/>'),
        (r"</sheetData>", '</sheetData><phoneticPr fontId="7" type="noConversion"/>'),
        (
            r"<worksheet ",
            '<worksheet xmlns:xr="http://schemas.microsoft.com/office/'
            'spreadsheetml/2014/revision" xr:uid="{00000000-0001-0000-0000-000000000000}" ',
        ),
    ],
)
def test_other_ways_to_write_the_same_sheet_are_not_changes(old: str, new: str) -> None:
    original = _bytes(_book())
    report = _report(original, _edit(original, SHEET, old, new))
    assert report.collateral == []
    assert report.unverified == {}


def test_an_unknown_element_is_reported_by_its_name() -> None:
    original = _bytes(_book())
    changed = _edit(original, SHEET, "</sheetData>", '</sheetData><futureRule on="1"/>')
    assert _report(original, changed).collateral == ["setting Sales!futureRule"]


def test_a_flattened_rich_text_cell_is_reported_unless_it_was_the_target() -> None:
    book = _book()
    book["Sales"]["A1"] = CellRichText("Net ", TextBlock(InlineFont(b=True), "profit"))
    original = _bytes(book)
    flat = load_workbook(BytesIO(original))
    assert _report(original, _bytes(flat)).collateral == ["rich text Sales!A1"]
    flat["Sales"]["A1"] = "Net loss"
    report = _report(original, _bytes(flat), "A1")
    assert report.requested == ["cell Sales!A1"]
    assert report.allowed_consequences == ["rich text Sales!A1"]
    assert report.collateral == []


def test_a_moved_sheet_is_reported_and_an_added_one_is_named_once() -> None:
    book = _book()
    book.active = 0
    original = _bytes(book)
    book.create_sheet("New")
    assert _report(original, _bytes(book)).collateral == [
        "freeze New",
        "layout New",
        "print New",
        "sheet New",
        "tab_color New",
        "visibility New",
    ]
    moved = _book()
    moved.move_sheet("Archive", -1)
    moved.active = 1
    assert _report(original, _bytes(moved)).collateral == ["sheet order "]


def test_the_rows_kept_in_two_records_of_one_link_are_compared_through_it() -> None:
    original = _bytes(_book())
    with ZipFile(BytesIO(original)) as package:
        rels = package.read("xl/_rels/workbook.xml.rels").decode()
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/customXml"
    link = f'<Relationship Id="own" Type="{kind}" Target="/customXml/item1.xml"/></Relationships>'

    def linked(text: str) -> bytes:
        out = BytesIO()
        with ZipFile(BytesIO(original)) as source, ZipFile(out, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name == "xl/_rels/workbook.xml.rels":
                    data = rels.replace("</Relationships>", link).encode()
                target.writestr(name, data)
            target.writestr("customXml/item1.xml", f"<case>{text}</case>")
        return out.getvalue()

    assert _report(linked("17"), linked("18")).collateral == ["related customXml"]
