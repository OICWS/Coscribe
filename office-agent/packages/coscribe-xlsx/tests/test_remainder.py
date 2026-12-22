"""What no typed field covers is still compared, by content and not by how it was written."""

from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_xlsx import Differences, Scope, compare_fields
from coscribe_xlsx.parts import sheet_parts
from coscribe_xlsx.remainder import remainder
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

SHEET = "xl/worksheets/sheet1.xml"
_DRAWING = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _book() -> Workbook:
    book = Workbook()
    # Two books made in different seconds would differ in their creation date.
    book.properties.created = datetime(2026, 1, 1)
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


def _shared(inline: bytes) -> bytes:
    """The same workbook with the text of Sales!A1 in the shared string table."""
    with ZipFile(BytesIO(inline)) as package:
        found = re.search(r'<c r="A1"[^>]*><is>(.*?)</is></c>', package.read(SHEET).decode())
    assert found
    data = _edit(inline, SHEET, re.escape(found[0]), '<c r="A1" t="s"><v>0</v></c>')
    package_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
    data = _edit(
        data,
        "[Content_Types].xml",
        "</Types>",
        f'<Override PartName="/xl/sharedStrings.xml" ContentType="{package_type}"/></Types>',
    )
    data = _edit(
        data,
        "xl/_rels/workbook.xml.rels",
        "</Relationships>",
        '<Relationship Id="rIdText" Target="sharedStrings.xml" Type="http://schemas.openxmlformats'
        '.org/officeDocument/2006/relationships/sharedStrings"/></Relationships>',
    )
    out = BytesIO(data)
    with ZipFile(out, "a") as target:
        main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        target.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main}"><si>{found[1]}</si></sst>')
    return out.getvalue()


def test_rich_text_may_move_between_the_shared_table_and_its_cell() -> None:
    book = _book()
    book.active["A1"] = CellRichText("Net ", TextBlock(InlineFont(b=True), "profit"))
    inline = _bytes(book)
    assert _report(_shared(inline), inline).collateral == []
    book.active["A1"] = CellRichText("Net ", TextBlock(InlineFont(i=True), "profit"))
    assert _report(_shared(inline), _bytes(book)).collateral == ["rich text Sales!A1"]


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


def test_a_new_value_may_change_the_shown_text_of_its_link_but_not_the_tooltip() -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    def linked(value: str, tip: str) -> bytes:
        book = _book()
        book["Sales"]["A1"] = value
        link = Hyperlink(ref="A1", location="Archive!A1", tooltip=tip, display=value)
        book["Sales"]["A1"].hyperlink = link
        return _bytes(book)

    report = _report(linked("Old", "Open"), linked("New", "Open"), "A1")
    assert (report.allowed_consequences, report.collateral) == (["link text Sales!A1"], [])
    report = _report(linked("Old", "Open"), linked("New", "Closed"), "A1")
    assert report.collateral == ["link text Sales!A1"]


@pytest.mark.parametrize(("option", "year"), [({}, 2024), ({"date1904": "1"}, 2028)])
def test_a_date_kept_from_a_formula_follows_the_date_system(option: Any, year: int) -> None:
    def kept(date: datetime) -> Any:
        rows = ((("d", date),),)
        return {
            ("", "setting", "workbookPr"): [("workbookPr", option, None, ())],
            ("Report", "pivot data", "P"): ("Sales", "A1:A2", rows),
            ("Sales", "cell", "A2"): ("f", "=B2"),
            ("Sales", "recalculated", "A2"): ("n", "45292"),
        }

    scope = Scope(kept(datetime(2000, 1, 1)), requested={("Sales", "cell", "A2")})
    key = ("Report", "pivot data", "P")
    right = datetime(year, 1, 1 if year == 2024 else 2)
    assert scope.classify(key, kept(right)) == "allowed_consequences"
    assert scope.classify(key, kept(right.replace(year=year + 1))) == "collateral"


def test_a_very_large_source_is_not_listed_cell_by_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    import openpyxl.utils

    def never(column: int) -> str:
        raise AssertionError("the source range was written out")

    monkeypatch.setattr(openpyxl.utils, "get_column_letter", never)
    key = ("Report", "pivot data", "P")
    scope = Scope({key: ("Sales", "A1:J1048576", ())}, requested={("Sales", "cell", "A2")})
    assert scope.classify(key, {key: ("Sales", "A1:J1048576", ((("n", 1),),))}) == "collateral"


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


def _pivot(subtotal: str, tail: str = "") -> bytes:
    original = _bytes(_book())
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    table = (
        f'<pivotTableDefinition xmlns="{main}" name="P"><dataFields>'
        f'<dataField name="Total" fld="0" subtotal="{subtotal}"/></dataFields>{tail}'
        "</pivotTableDefinition>"
    )
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="r1" Type="{rel}/pivotTable" Target="/xl/pivotTables/pivotTable1.xml"/>'
        "</Relationships>"
    )
    out = BytesIO(original)
    with ZipFile(out, "a") as package:
        package.writestr("xl/worksheets/_rels/sheet1.xml.rels", rels)
        package.writestr("xl/pivotTables/pivotTable1.xml", table)
    return out.getvalue()


def _harmless(before: bytes, after: bytes) -> dict[str, bool]:
    fields = []
    for data in (before, after):
        with ZipFile(BytesIO(data)) as package:
            parts = sheet_parts({name: package.read(name) for name in package.namelist()})
            fields.append(remainder(package, parts))
    scope = Scope(fields[0])
    outside = scope.differences(fields[1]).outside
    return {
        f"{kind} {address}": scope.incidental((s, kind, address), fields[1])
        for s, kind, address in outside
    }


def test_only_display_options_of_a_pivot_table_may_go() -> None:
    extension = '<extLst><ext uri="{962EF5D1-5CA2-4c93-8EF4-DBF5C05439D2}"><x/></ext></extLst>'
    assert _harmless(_pivot("sum", extension), _pivot("sum")) == {"pivot layout P": True}
    assert _harmless(_pivot("sum"), _pivot("average")) == {"pivot layout P": False}
    assert _harmless(_pivot("sum"), _pivot("sum", extension)) == {"pivot layout P": False}


def test_a_caption_that_says_true_is_not_the_caption_1() -> None:
    def captioned(name: str, option: str) -> bytes:
        tail = f'<rowItems/><pivotTableStyleInfo name="{name}" showRowHeaders="{option}"/>'
        return _pivot("sum", tail)

    assert _harmless(captioned("true", "1"), captioned("true", "true")) == {}
    assert _harmless(captioned("true", "1"), captioned("1", "1")) == {"pivot layout P": False}


def test_a_note_box_may_move_but_the_label_of_a_control_may_not_change() -> None:
    from openpyxl.comments import Comment

    book = _book()
    book["Sales"]["A1"].comment = Comment("Check", "Ann")
    original = _bytes(book)
    with ZipFile(BytesIO(original)) as package:
        (part,) = [name for name in package.namelist() if name.endswith(".vml")]
    moved = _edit(original, part, "margin-left:[0-9.]+", "margin-left:7")
    assert _harmless(original, moved) == {"setting legacyDrawing": True}
    box = _edit(original, part, 'ObjectType="Note"', 'ObjectType="Checkbox"')
    changed = _edit(box, part, "margin-left:[0-9.]+", "margin-left:7")
    assert _harmless(box, changed) == {"setting legacyDrawing": False}


def test_a_date_system_or_a_reworded_title_is_never_a_harmless_loss() -> None:
    book = _book()
    book.properties.title = "Q3"
    original = _bytes(book)
    dates = _edit(original, "xl/workbook.xml", "<workbookPr ?/>", '<workbookPr date1904="1"/>')
    assert _harmless(original, dates) == {"setting workbookPr": False}
    for option, harmless in (('showObjects="none"', False), ('backupFile="1"', True)):
        changed = _edit(original, "xl/workbook.xml", "<workbookPr ?/>", f"<workbookPr {option}/>")
        assert _harmless(original, changed) == {"setting workbookPr": harmless}
    title = _edit(original, "docProps/core.xml", "Q3", "Q4")
    assert _harmless(original, title) == {"document property title": False}
    gone = _edit(original, "docProps/core.xml", "<dc:title.*?</dc:title>", "")
    assert _harmless(original, gone) == {"document property title": True}


def test_which_header_prints_is_not_a_harmless_loss() -> None:
    book = _book()
    book["Sales"].oddFooter.center.text = "Page"
    book["Sales"].evenFooter.center.text = "Confidential"
    book["Sales"].HeaderFooter.differentOddEven = True
    original = _bytes(book)
    part = "xl/worksheets/sheet1.xml"
    for setting, harmless in (
        ('differentOddEven="0"', False),
        ('differentOddEven="1" differentFirst="1"', False),
        ('differentOddEven="1" scaleWithDoc="0"', True),
    ):
        changed = _edit(original, part, 'differentOddEven="1"', setting)
        assert _harmless(original, changed) == {"setting headerFooter": harmless}


def test_a_chart_may_lose_its_name_but_not_be_hidden() -> None:
    from openpyxl.chart import BarChart, Reference

    book = _book()
    chart = BarChart()
    chart.add_data(Reference(book["Sales"], min_col=2, min_row=1, max_row=2))
    book["Sales"].add_chart(chart, "D4")
    original = _bytes(book)
    part = "xl/drawings/drawing1.xml"
    named = _edit(original, part, 'name="Chart 1"', 'name="Net profit"')
    assert _harmless(named, original) == {"chart frame D4": True}
    hidden = _edit(original, part, 'name="Chart 1"', 'name="Chart 1" hidden="1"')
    assert _harmless(original, hidden) == {"chart frame D4": False}
    assert _harmless(original, named) == {"chart frame D4": False}
    unprinted = _edit(original, part, "<clientData ?/>", '<clientData fPrintsWithSheet="0"/>')
    assert _harmless(original, unprinted) == {"chart frame D4": False}


def test_a_picture_may_lose_its_name_but_not_its_content_or_place() -> None:
    from openpyxl.drawing.image import Image

    Pixels = pytest.importorskip("PIL.Image")

    def pictured(color: str, at: str = "D4") -> bytes:
        data = BytesIO()
        Pixels.new("RGB", (8, 8), color).save(data, "PNG")
        book = _book()
        book["Sales"].add_image(Image(data), at)
        return _bytes(book)

    original = pictured("red")
    renamed = _edit(original, "xl/drawings/drawing1.xml", 'name="Image 1"', 'name="Logo"')
    assert _harmless(renamed, original) == {"object D4": True}
    assert _harmless(original, pictured("blue")) == {"object D4": False}
    drawing = "xl/drawings/drawing1.xml"
    effect = f'<a:grayscl xmlns:a="{_DRAWING}"/>'
    for old, new in (
        ('name="Image 1"', 'name="Image 1" hidden="1"'),
        ('name="Image 1"', 'name="Net loss"'),
        ("<clientData ?/>", '<clientData fPrintsWithSheet="0"/>'),
        ("(<a:blip [^>]*)/>", rf"\1>{effect}</a:blip>"),
    ):
        assert _harmless(original, _edit(original, drawing, old, new)) == {"object D4": False}
    faded = _edit(original, drawing, "(<a:blip [^>]*)/>", rf"\1>{effect}</a:blip>")
    assert _harmless(faded, original) == {"object D4": True}
    wider = _edit(original, "xl/drawings/drawing1.xml", 'cx="[0-9]+"', 'cx="9"')
    assert _harmless(original, wider) == {"object D4": False}


def test_the_text_of_a_shape_is_never_a_harmless_loss() -> None:
    pytest.importorskip("PIL.Image")
    from openpyxl.drawing.image import Image
    from PIL import Image as Pixels

    def boxed(text: str) -> bytes:
        data = BytesIO()
        Pixels.new("RGB", (8, 8)).save(data, "PNG")
        book = _book()
        book["Sales"].add_image(Image(data), "D4")
        run = f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>"
        box = f'<sp xmlns:a="{_DRAWING}"><txBody>{run}</txBody></sp>'
        return _edit(_bytes(book), "xl/drawings/drawing1.xml", r"(?s)<pic>.*?</pic>", box)

    assert _harmless(boxed("Net profit"), boxed("Net loss")) == {"object D4": False}
