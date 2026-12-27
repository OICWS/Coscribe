"""Range boundaries and missing rows in streaming XLSX reads."""

import re
from collections.abc import Callable
from datetime import date, datetime
from io import BytesIO
from zipfile import ZipFile

import pytest
from coscribe_xlsx import (
    Scope,
    SheetReadError,
    open_workbook,
    read_sheet,
    shown_text,
    snapshot,
    stored_text,
)
from openpyxl import Workbook


def test_blanks_dates_and_literals_in_a_sparse_range() -> None:
    book = Workbook()
    sales = book.create_sheet("Sales")
    sales["C2"] = date(2026, 12, 19)
    sales["B2"] = False
    sales["D2"] = "Monthly"
    stream = BytesIO()
    book.save(stream)
    cells = read_sheet(stream.getvalue(), "Sales", "$B$2:D3").cells
    assert [(cell.address, cell.value) for cell in cells] == [
        ("B2", False),
        ("C2", "2026-12-19T00:00:00"),
        ("D2", "Monthly"),
        ("B3", None),
        ("C3", None),
        ("D3", None),
    ]


@pytest.mark.parametrize("area", ["B:A", "B2:A1", "XFE1", "A1048577", "A1:A1001", "A1,B2", "2:5"])
def test_invalid_ranges_are_rejected_before_opening_the_workbook(area: str) -> None:
    with pytest.raises(SheetReadError):
        read_sheet(b"", "Sales", area)


def _saved(book: Workbook, changes: dict[str, Callable[[str], str]] | None = None) -> bytes:
    """The workbook with the parts of these file names rewritten."""
    plain, out = BytesIO(), BytesIO()
    book.save(plain)
    with ZipFile(plain) as source, ZipFile(out, "w") as target:
        for name in source.namelist():
            data = source.read(name).decode()
            if change := (changes or {}).get(name.rpartition("/")[2]):
                data = change(data)
            target.writestr(name, data)
    return out.getvalue()


def _shared(text: str) -> bytes:
    """A workbook with this text of A1 in the shared table, where Excel keeps texts."""
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings"
    content = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
    link = f'<Relationship Id="rId99" Type="{kind}" Target="sharedStrings.xml"/></Relationships>'
    part = f'<Override PartName="/xl/sharedStrings.xml" ContentType="{content}"/></Types>'
    data = _saved(
        _sheet(A1="x"),
        {
            "sheet1.xml": lambda xml: re.sub("<c .*</c>", '<c r="A1" t="s"><v>0</v></c>', xml),
            "workbook.xml.rels": lambda xml: xml.replace("</Relationships>", link),
            "[Content_Types].xml": lambda xml: xml.replace("</Types>", part),
        },
    )
    out = BytesIO(data)
    with ZipFile(out, "a") as archive:
        archive.writestr(
            "xl/sharedStrings.xml", f'<sst xmlns="{main}"><si><t>{text}</t></si></sst>'
        )
    return out.getvalue()


def _sheet(**cells: object) -> Workbook:
    book = Workbook()
    # openpyxl writes the time of saving, so two samples would differ by a second.
    book.properties.created = datetime(2026, 1, 1)
    for address, value in cells.items():
        book.active[address] = value
    return book


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("Box005F_R12", "Box005F_R12"),
        ("x005F_", "x005F_"),
        ("_x005F_x0041_", "_x0041_"),
        ("_x005F_", "_"),
        ("a_x000D_b", "a\rb"),
        ("_xD83D__xDE00_", "\U0001f600"),
        ("_x00G1_", "_x00G1_"),
    ],
)
@pytest.mark.parametrize("kind", ["shared", "inline", "result"])
def test_a_text_reads_as_excel_shows_it(stored: str, shown: str, kind: str) -> None:
    data = _shared(stored)
    if kind != "shared":
        cell = {
            "inline": f'<c r="A1" t="inlineStr"><is><t>{stored}</t></is></c>',
            "result": f'<c r="A1" t="str"><f>B1</f><v>{stored}</v></c>',
        }[kind]
        data = _saved(_sheet(A1="x"), {"sheet1.xml": lambda xml: re.sub("<c r=.*?</c>", cell, xml)})
    (cell_read,) = read_sheet(data, "Sheet", "A1").cells
    assert (cell_read.cached_value if kind == "result" else cell_read.value) == shown

    saved = BytesIO()
    open_workbook(BytesIO(data)).save(saved)
    if kind != "result":
        assert snapshot(saved.getvalue()) == snapshot(data)
    assert shown_text(stored_text(shown)) == shown


def test_texts_that_only_differ_in_an_escape_are_different() -> None:
    texts = ["Cratex005F_L73", "CrateL73", "_x005F_x0041_", "_x0041_"]
    found = [snapshot(_shared(text))["Sheet", "cell", "A1"] for text in texts]
    assert len(set(found)) == len(texts)


@pytest.mark.parametrize("target", ["worksheets/sheet1.xml", "./worksheets/sheet1.xml"])
def test_a_sheet_is_compared_whatever_way_its_link_is_written(target: str) -> None:
    linked = {"workbook.xml.rels": lambda xml: xml.replace("/xl/worksheets/sheet1.xml", target)}
    assert target in linked["workbook.xml.rels"]("/xl/worksheets/sheet1.xml")

    was = snapshot(_saved(_sheet(A1=1), linked))
    now = snapshot(_saved(_sheet(A1=2), linked))
    assert {key for key in was if was[key] != now.get(key)} == {("Sheet", "cell", "A1")}


@pytest.mark.parametrize(
    ("cell", "missing"),
    [
        ('<c r="B1" t="str"><f>A1</f></c>', True),
        ('<c r="B1" t="str"><f>A1</f><v/></c>', False),
        ('<c r="B1" t="str"><f>A1</f><v>OK</v></c>', False),
        ('<c r="B1"><f>A1</f></c>', True),
        ('<c r="B1"><f>A1</f><v/></c>', True),
        ('<c r="B1"><f>A1</f><v>0</v></c>', False),
        ('<c r="B1" t="e"><f>A1</f><v>#N/A</v></c>', False),
    ],
)
def test_a_formula_without_a_saved_result_is_named(cell: str, missing: bool) -> None:
    book = _sheet(A1=1, B1="=A1")
    data = _saved(book, {"sheet1.xml": lambda xml: re.sub('<c r="B1".*?</c>', cell, xml)})
    fields = snapshot(data)
    expected = {("Sheet", "recalculated", "B1"): "missing_formula_cache"} if missing else {}
    assert Scope(fields).differences(fields).unverified == expected


@pytest.mark.parametrize("left_out", ["cells", "rows", "both", "some"])
def test_cells_without_an_address_are_told_apart(left_out: str) -> None:
    def bare(xml: str) -> str:
        if left_out in ("rows", "both"):
            xml = xml.replace('<row r="3"', "<row", 1).replace('<row r="2"', "<row", 1)
        kept = {"C2"} if left_out == "some" else {"B2"}
        for address in ("A2", "B2", "C2", "D2", "A3"):
            if left_out != "rows" and address not in kept:
                xml = xml.replace(f'<c r="{address}"', "<c", 1)
        return xml

    def results(xml: str) -> str:
        return (
            xml.replace("<f>A1</f><v></v>", "<f>A1</f><v>7</v>")
            .replace("<f>1/0</f><v></v>", "<f>1/0</f><v>#DIV/0!</v>")
            .replace('<c r="D2"', '<c r="D2" t="e"')
        )

    book = _sheet(A1=7, A2="=A1", B2="=A1", C2="=A1", D2="=1/0", A3="=A1")
    whole = _saved(book, {"sheet1.xml": results})
    odd = _saved(book, {"sheet1.xml": lambda xml: bare(results(xml))})
    assert odd != whole
    fields = snapshot(odd)
    assert fields == snapshot(whole)
    assert fields["Sheet", "recalculated", "D2"] == ("e", "#DIV/0!")


_DYNAMIC = "OFFSET(Sheet!$A$1,0,0,5,4)"


@pytest.mark.parametrize(
    ("name", "was", "now"),
    [
        ("Print_Area", _DYNAMIC, _DYNAMIC.replace("5,4", "5,6")),
        ("Print_Area", "Sheet!$A$1:INDEX(Sheet!$D:$D,9)", "Sheet!$A$1:INDEX(Sheet!$F:$F,9)"),
        ("Print_Area", f"Sheet!$A$1:$B$2,{_DYNAMIC}", "Sheet!$A$1:$B$2"),
        ("Print_Area", "Sheet!$A:$D", "Sheet!$A:$F"),
        ("Print_Area", "Sheet!$A$1:$D$9", "Sheet!$A$1:$F$9"),
        ("Print_Titles", "OFFSET(Sheet!$1:$1,0,0)", "OFFSET(Sheet!$1:$1,1,0)"),
        ("Print_Titles", "Sheet!$A:$A,Sheet!$1:$1", "Sheet!$A:$B,Sheet!$1:$1"),
        ("Criteria", "Sheet!$H$5:$H$6", "Sheet!$K$8:$K$9"),
        ("Extract", "Sheet!$H$5:$H$6", "Sheet!$K$8:$K$9"),
    ],
)
def test_a_changed_or_removed_print_setting_is_found_and_kept(
    name: str, was: str, now: str
) -> None:
    def file(text: str) -> bytes:
        defined = f'<definedName name="_xlnm.{name}" localSheetId="0">{text}</definedName>'
        names = f"<definedNames>{defined if text else ''}</definedNames>"
        return _saved(
            _sheet(A1=1),
            {"workbook.xml": lambda xml: re.sub(r"<definedNames ?/>", names, xml)},
        )

    before = snapshot(file(was))
    for text in (now, ""):
        assert Scope(before).differences(snapshot(file(text))).collateral
    saved = BytesIO()
    open_workbook(BytesIO(file(was))).save(saved)
    assert not Scope(before).differences(snapshot(saved.getvalue())).collateral


@pytest.mark.parametrize("holder", ["column", "row"])
def test_a_format_that_only_changes_its_text_is_found_on_a_whole_column_or_row(
    holder: str,
) -> None:
    def file(unit: str) -> bytes:
        book = _sheet(A1=1)
        sheet = book.active
        dimension = sheet.column_dimensions["C"] if holder == "column" else sheet.row_dimensions[3]
        dimension.number_format = f'0.0" {unit}"'
        return _saved(book)

    before = snapshot(file("ppm"))
    assert Scope(before).differences(before).collateral == []
    found = Scope(before).differences(snapshot(file("ppb"))).collateral
    assert found == [f"{holder} Sheet!{'C' if holder == 'column' else '3'}"]
