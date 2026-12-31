"""Run on the installed engine alone as well as in the App's workspace."""

from __future__ import annotations

import os
from copy import deepcopy
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_xlsx import (
    CellReplacement,
    EditRefused,
    StaleRevision,
    edit_copy,
    edit_workbook,
    inspect_file,
    inspect_workbook,
    open_workbook,
    write_in_schema_order,
)
from coscribe_xlsx.parts import NAMESPACE as S
from coscribe_xlsx.patch import CellPatch
from lxml import etree
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.data_source import NumData, NumVal
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table

SHEET = "Q1 Sales"
GRID = "xl/worksheets/sheet1.xml"
SECOND = "xl/worksheets/sheet2.xml"
CHART = "xl/charts/chart1.xml"
BOOK = "xl/workbook.xml"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
X15 = "http://schemas.microsoft.com/office/spreadsheetml/2010/11/main"
C14 = "http://schemas.microsoft.com/office/drawing/2007/8/2/chart"
CHANGE = CellReplacement(SHEET, "B2", 10, 11)


def _change(data: bytes, part: str, action: Any) -> bytes:
    def rewrite(content: bytes) -> bytes:
        root = etree.fromstring(content)
        action(root)
        return etree.tostring(root, encoding="utf-8")

    return _change_bytes(data, part, rewrite)


def _change_bytes(data: bytes, part: str, action: Any) -> bytes:
    target = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(target, "w") as dst:
        assert part in src.namelist()
        for info in src.infolist():
            content = src.read(info)
            if info.filename == part:
                content = action(content)
            dst.writestr(info, content)
    return target.getvalue()


def _cell(sheet: Any, address: str) -> Any:
    found = sheet.findall(f".//{S}c[@r='{address}']")
    assert len(found) == 1
    return found[0]


def _cache(address: str, number: str) -> Any:
    def put(sheet: Any) -> None:
        _cell(sheet, address).find(S + "v").text = number

    return put


def _formula(address: str, text: str) -> Any:
    def put(sheet: Any) -> None:
        _cell(sheet, address).find(S + "f").text = text

    return put


@pytest.fixture(scope="module")
def native() -> bytes:
    from openpyxl.chart.pie_chart import ProjectedPieChart
    from openpyxl.pivot.table import TableDefinition
    from openpyxl.styles.fonts import Font

    wb = Workbook()
    sheet = wb.active
    sheet.title = SHEET
    sheet.freeze_panes = "B2"
    sheet.append(["Region", "Units", "Rate", "Revenue", "Notes", "Active", "Date"])
    sheet.append(["East", 10, 12, "=B2*C2", "same", True, date(2026, 1, 3)])
    sheet.append(["西区", 20, 25, "=B3*C3", "same", False])
    sheet["B2"].number_format = "#,##0.00"
    sheet["B4"].number_format = "0.00"
    sheet["D4"] = "=SUM(D2:D3)"
    sheet.merge_cells("A6:B6")
    sheet["A6"] = "Merged"
    sheet.add_table(Table(displayName="Expenses", ref="A1:C3"))
    wb.defined_names.add(DefinedName("Total", attr_text="'Q1 Sales'!$D$4"))
    board = wb.create_sheet("Board")
    board["A1"] = "Revenue"
    board["A2"] = "='Q1 Sales'!D4+2"
    chart = BarChart()
    chart.title = "Revenue per region"
    chart.add_data(Reference(sheet, min_col=4, min_row=2, max_row=3))
    chart.series[0].val.numRef.numCache = NumData(
        ptCount=2, pt=[NumVal(idx=0, v=120), NumVal(idx=1, v=500)]
    )
    board.add_chart(chart, "C2")
    stream = BytesIO()
    with pytest.MonkeyPatch.context() as patch:
        for cls, field in (
            (Font, "__elements__"),
            (ProjectedPieChart, "__elements__"),
            (TableDefinition, "__attrs__"),
        ):
            patch.setattr(cls, field, getattr(cls, field))
        write_in_schema_order()
        wb.save(stream)
    data = stream.getvalue()
    for part, at, number in [
        (GRID, "D2", "120"),
        (GRID, "D3", "500"),
        (GRID, "D4", "620"),
        (SECOND, "A2", "622"),
    ]:
        data = _change(data, part, _cache(at, number))
    return data


def _edit(data: bytes, *ops: CellReplacement) -> Any:
    return edit_workbook(data, sha256(data).hexdigest(), ops or [CHANGE])


def _excel_book(book: Any) -> None:
    etree.cleanup_namespaces(book, top_nsmap={"x15": X15}, keep_ns_prefixes=["x15"])
    book.set(MC + "Ignorable", "x15")
    paths = etree.Element(MC + "AlternateContent")
    choice = etree.SubElement(paths, MC + "Choice", Requires="x15")
    etree.SubElement(
        choice, "{http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac}absPath", url="C:/"
    )
    book.find(S + "workbookPr").addnext(paths)
    ext = etree.SubElement(
        etree.SubElement(book, S + "extLst"),
        S + "ext",
        uri="{140A7094-0E35-4892-8432-C4D2E57EDEB5}",
    )
    etree.SubElement(ext, f"{{{X15}}}workbookPr", chartTrackingRefBase="1")


def _excel_style(chart: Any) -> None:
    styles = etree.Element(MC + "AlternateContent")
    choice = etree.SubElement(styles, MC + "Choice", nsmap={"c14": C14}, Requires="c14")
    etree.SubElement(choice, f"{{{C14}}}style", val="102")
    etree.SubElement(etree.SubElement(styles, MC + "Fallback"), C + "style", val="2")
    chart.find(C + "chart").addprevious(styles)


@pytest.fixture(scope="module")
def excel_markup(native: bytes) -> bytes:
    return _change(_change(native, BOOK, _excel_book), CHART, _excel_style)


def test_excel_compatibility_markup_survives_a_chart_cache_update(excel_markup: bytes) -> None:
    result = _edit(excel_markup)
    assert set(result.changed_members) == {GRID, SECOND, CHART}
    with ZipFile(BytesIO(excel_markup)) as before, ZipFile(BytesIO(result.data)) as saved:
        assert before.read(BOOK) == saved.read(BOOK)
        chart = etree.fromstring(before.read(CHART))
        chart.find(f".//{C}pt/{C}v").text = "132"
        assert etree.tostring(chart) == etree.tostring(etree.fromstring(saved.read(CHART)))
    cached = open_workbook(BytesIO(result.data), data_only=True)
    assert [cached[SHEET][a].value for a in ("B2", "D2", "D4")] == [11, 132, 632]
    assert cached["Board"]["A2"].value == 634


@pytest.mark.parametrize(
    "damage",
    [
        lambda block: block.find(f"{MC}Fallback/{C}style").set("val", "102"),
        lambda block: block.getparent().append(block),
        lambda block: block.remove(block.find(MC + "Choice")),
        lambda block: block.find(MC + "Choice").set("Requires", "undeclared"),
        lambda block: etree.SubElement(block, MC + "Fallback"),
        lambda block: block.find(MC + "Fallback").set("Requires", "c14"),
        lambda block: setattr(block, "tail", "bad text"),
    ],
)
def test_excel_fallback_is_checked_in_its_original_position(
    excel_markup: bytes, damage: Any
) -> None:
    def invalid(chart: Any) -> None:
        damage(chart.find(MC + "AlternateContent"))

    with pytest.raises(EditRefused, match="original Excel file.*format error"):
        _edit(_change(excel_markup, CHART, invalid))


@pytest.mark.parametrize(
    "damage",
    [
        lambda group: etree.SubElement(group, S + "ext", uri="broken"),
        lambda group: etree.SubElement(group[0], "{urn:other}secondPayload"),
        lambda group: group.getparent().insert(0, group),
        lambda group: group.getparent().append(deepcopy(group)),
    ],
)
def test_extension_cleanup_cannot_hide_broken_markup(excel_markup: bytes, damage: Any) -> None:
    def invalid(book: Any) -> None:
        damage(book.find(S + "extLst"))

    with pytest.raises(EditRefused, match="original Excel file.*format error"):
        _edit(_change(excel_markup, BOOK, invalid))


@pytest.fixture(scope="module")
def shared_sales(excel_markup: bytes) -> bytes:
    def fill_down(sheet: Any) -> None:
        top = _cell(sheet, "D2").find(S + "f")
        top.attrib.update({"t": "shared", "si": "0", "ref": "D2:D3"})
        next_formula = _cell(sheet, "D3").find(S + "f")
        next_formula.attrib.update({"t": "shared", "si": "0"})
        next_formula.text = None

    return _change(excel_markup, GRID, fill_down)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16le", "utf-16be"])
def test_shared_formula_spelling_survives_a_cache_update(
    shared_sales: bytes, encoding: str
) -> None:
    master = f"""<x:f xmlns:x="{S[1:-1]}" t='shared' si="0" ref='D2:D3'>B2&#42;C2</x:f>"""
    follower = """<f t='shared' si="0"></f>"""
    comment = """<!-- <f t="shared" si="0"/> -->"""

    def spellings(content: bytes) -> bytes:
        text = content.decode().replace('<f t="shared" si="0" ref="D2:D3">B2*C2</f>', master)
        text = text.replace('<f t="shared" si="0"/>', follower)
        xml = text.replace(master, comment + master)
        return (f'<?xml version="1.0" encoding="{encoding}"?>' + xml).encode(encoding)

    data = _change_bytes(shared_sales, GRID, spellings)
    result = _edit(data, CellReplacement(SHEET, "B3", 20, 21))
    with ZipFile(BytesIO(result.data)) as after:
        xml = after.read(GRID)
        assert (comment + master).encode(encoding) in xml
        assert (follower + "<v>525</v>").encode(encoding) in xml


@pytest.mark.parametrize(
    ("mixed", "old", "new"),
    [
        (False, b"B2*C2", b"B2&#42;C2"),
        (True, b"B3*C3", b"B3&#42;C3"),
        (False, b' si="0"', b' si="7"'),
        (False, b' ref="D2:D3"', b' ref="D2:D4"'),
        (False, b'<f t="shared" si="0"/>', b'<f t="shared" si="0">B3*C3</f>'),
    ],
)
def test_modified_shared_formula_blocks_publication(
    shared_sales: bytes,
    mixed_sales: bytes,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mixed: bool,
    old: bytes,
    new: bytes,
) -> None:
    original = mixed_sales if mixed else shared_sales
    write = CellPatch.save

    def inject(self: CellPatch, target: Path) -> Any:
        report = write(self, target)
        data = _change_bytes(target.read_bytes(), GRID, lambda b: b.replace(old, new))
        target.write_bytes(data)
        return report

    monkeypatch.setattr(CellPatch, "save", inject)
    source = tmp_path / "source.xlsx"
    source.write_bytes(original)
    with pytest.raises(EditRefused, match="Collateral"):
        edit_copy(source, tmp_path / "copy.xlsx", sha256(original).hexdigest(), [CHANGE])
    assert source.read_bytes() == original and list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize(
    ("edit", "sales", "board"),
    [
        (CHANGE, [132, 500, 632], [71, 312, 634, 102, 702]),
        (CellReplacement(SHEET, "B3", 20, 21), [120, 525, 645], [69, 287, 647, 104, 716]),
    ],
)
@pytest.mark.parametrize("mixed", [False, True])
def test_shared_formulas_move_both_axes_and_keep_their_xml(
    shared_sales: bytes, edit: CellReplacement, sales: list[int], board: list[int], mixed: bool
) -> None:
    def fill_rectangle(sheet: Any) -> None:
        sheet.find(S + "dimension").set("ref", "A1:C2")
        for at, value in [("B1", 69), ("C1", 287), ("B2", 102), ("C2", 690)]:
            row = sheet.find(f"{S}sheetData/{S}row[@r='{at[1]}']")
            cell = etree.SubElement(row, S + "c", r=at)
            formula = etree.SubElement(cell, S + "f", t="shared", si="0")
            if at == "B1":
                formula.set("ref", "B1:C2")
                formula.text = "SUM('Q1 Sales'!B2:C2)+'Q1 Sales'!$B2+'Q1 Sales'!C$2+'Q1 Sales'!$C$3"
            elif mixed and at in {"C1", "B2"}:
                formula.clear()
                formula.text = {
                    "C1": "SUM('Q1 Sales'!C2:D2)+'Q1 Sales'!$B2+'Q1 Sales'!D$2+'Q1 Sales'!$C$3",
                    "B2": "SUM('Q1 Sales'!B3:C3)+'Q1 Sales'!$B3+'Q1 Sales'!C$2+'Q1 Sales'!$C$3",
                }[at]
            etree.SubElement(cell, S + "v").text = str(value)

    data = _change(shared_sales, SECOND, fill_rectangle)
    result = _edit(data, edit)
    assert set(result.changed_members) == {GRID, SECOND, CHART}
    with ZipFile(BytesIO(data)) as before, ZipFile(BytesIO(result.data)) as saved:
        for part in (GRID, SECOND):
            original = etree.fromstring(before.read(part))
            written = etree.fromstring(saved.read(part))
            assert [etree.tostring(f) for f in original.iter(S + "f")] == [
                etree.tostring(f) for f in written.iter(S + "f")
            ]
        chart = etree.fromstring(saved.read(CHART))
        assert [int(v.text) for v in chart.findall(f".//{C}pt/{C}v")] == sales[:2]
    wb = open_workbook(BytesIO(result.data), data_only=True)
    assert [wb[SHEET][a].value for a in ("D2", "D3", "D4")] == sales
    assert [wb["Board"][a].value for a in ("B1", "C1", "A2", "B2", "C2")] == board


@pytest.mark.parametrize(
    ("change", "at"),
    [
        (lambda master, follower: master.clear(), "D3"),
        (lambda master, follower: setattr(master, "text", None), "D2"),
        (lambda master, follower: master.attrib.pop("ref"), "D2"),
        (lambda master, follower: master.set("ref", "C2:D3"), "D2"),
        (lambda master, follower: master.set("ref", "D2:D1"), "D2"),
        (lambda master, follower: master.set("ref", "D2:D4"), "D2"),
        (lambda master, follower: master.set("ref", "D2:XFD1048576"), "D2"),
        (lambda master, follower: master.set("ref", "D2:D1048577"), "D2"),
        (lambda master, follower: master.set("ref", "D2: D3"), "D2"),
        (lambda master, follower: master.set("ref", "Board!D2:D3"), "D2"),
        (lambda master, follower: master.set("ref", "D2:D2"), "D3"),
        (lambda master, follower: follower.set("si", "1"), "D3"),
        (lambda master, follower: follower.attrib.pop("si"), "D3"),
        (lambda master, follower: follower.set("si", "-1"), "D3"),
        (lambda master, follower: follower.set("si", "4294967296"), "D3"),
        (lambda master, follower: follower.set("bx", "1"), "D3"),
        (lambda master, follower: follower.set("ref", "D3:D4"), "D3"),
        (lambda master, follower: setattr(follower, "text", "B3*C3"), "D3"),
        (lambda master, follower: setattr(master, "text", "SUMIF(A2:A3,1,B2)"), "D2"),
        (lambda master, follower: setattr(master, "text", "A1048576"), "D3"),
    ],
)
def test_unverified_shared_formulas_refuse_the_copy_by_cell(
    shared_sales: bytes, tmp_path: Path, change: Any, at: str
) -> None:
    def damage(sheet: Any) -> None:
        change(*(_cell(sheet, key).find(S + "f") for key in ("D2", "D3")))

    source, output = tmp_path / "source.xlsx", tmp_path / "copy.xlsx"
    data = _change(shared_sales, GRID, damage)
    source.write_bytes(data)
    with pytest.raises(EditRefused, match=f"Formula unverified at Q1 Sales!{at}"):
        edit_copy(source, output, sha256(data).hexdigest(), [CHANGE])
    assert source.read_bytes() == data and not output.exists()


@pytest.fixture(scope="module")
def mixed_sales(shared_sales: bytes) -> bytes:
    def ordinary(sheet: Any) -> None:
        formula = _cell(sheet, "D3").find(S + "f")
        formula.clear()
        formula.text = "B3*C3"

    return _change(shared_sales, GRID, ordinary)


def test_exact_ordinary_formula_inside_shared_range_keeps_its_markup(mixed_sales: bytes) -> None:
    literal = b"<f t='normal'>B3&#42;C3</f>"
    data = _change_bytes(mixed_sales, GRID, lambda b: b.replace(b"<f>B3*C3</f>", literal))
    result = _edit(data, CellReplacement(SHEET, "B3", 20, 21))
    with ZipFile(BytesIO(result.data)) as saved:
        grid = etree.fromstring(saved.read(GRID))
        assert _cell(grid, "D2").find(S + "f").get("ref") == "D2:D3"
        ordinary = _cell(grid, "D3")
        assert literal in saved.read(GRID)
        assert ordinary.findtext(S + "f") == "B3*C3"
        assert ordinary.findtext(S + "v") == "525"
        assert _cell(grid, "D4").findtext(S + "v") == "645"
        chart = etree.fromstring(saved.read(CHART))
        assert [int(v.text) for v in chart.findall(f".//{C}pt/{C}v")] == [120, 525]


def test_translator_cannot_normalize_a_mismatch(mixed_sales: bytes) -> None:
    # The translator collapses adjacent spaces before moving the references.
    data = _change(mixed_sales, GRID, _formula("D2", "B2  *C2"))
    data = _change(data, GRID, _formula("D3", "B3 *C3"))
    with pytest.raises(EditRefused, match="Formula unverified at Q1 Sales!D2"):
        _edit(data)


def test_mixed_range_cannot_replace_stale_chart_point(mixed_sales: bytes) -> None:
    def stale(chart: Any) -> None:
        chart.findall(f".//{C}pt/{C}v")[1].text = "501"

    data = _change(mixed_sales, CHART, stale)
    with pytest.raises(EditRefused, match="Chart value unverified at Q1 Sales!D3"):
        _edit(data, CellReplacement(SHEET, "B3", 20, 21))


def test_crossing_groups_cannot_claim_the_same_ordinary_cell(mixed_sales: bytes) -> None:
    def cross(sheet: Any) -> None:
        # C3:D3 and D2:D3 both predict B3*C3 at D3.
        node = _cell(sheet, "C3")
        formula = etree.Element(S + "f", t="shared", si="1", ref="C3:D3")
        formula.text = "A3*B3"
        node.insert(0, formula)

    with pytest.raises(EditRefused, match="Cannot verify shared formula range at Q1 Sales!D3"):
        _edit(_change(mixed_sales, GRID, cross))


def test_ordinary_member_counts_towards_translation_limit(
    mixed_sales: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("coscribe_xlsx.package._MAX_SHARED_BYTES", len(b"B2*C2"))
    with pytest.raises(EditRefused, match="Formula unverified at Q1 Sales!D3.*limit"):
        _edit(mixed_sales)


def test_mixed_range_cannot_replace_a_stale_result(mixed_sales: bytes) -> None:
    data = _change(mixed_sales, GRID, _cache("D3", "501"))
    with pytest.raises(EditRefused, match="formula cache at Q1 Sales!D3"):
        _edit(data, CellReplacement(SHEET, "B3", 20, 21))


@pytest.mark.parametrize(
    "replacement",
    [
        b"",
        b"<v>500</v>",
        b"<f>C3*B3</f><v>500</v>",
        b"<f>B3 *C3</f><v>500</v>",
        b"<f>B3*C3<!-- split --></f><v>500</v>",
        b'<f t="shared" si="1" ref="D3:D3">B3*C3</f><v>500</v>',
        b'<f t="array" ref="D3">B3*C3</f><v>500</v>',
    ],
)
def test_unproved_shared_range_member_blocks_publication(
    shared_sales: bytes, tmp_path: Path, replacement: bytes
) -> None:
    def replace_follower(sheet: Any) -> None:
        cell = _cell(sheet, "D3")
        if not replacement:
            cell.getparent().remove(cell)
            return
        cell[:] = etree.fromstring(
            b"<c xmlns='" + S[1:-1].encode() + b"'>" + replacement + b"</c>"
        )[:]

    source, output = tmp_path / "source.xlsx", tmp_path / "copy.xlsx"
    data = _change(shared_sales, GRID, replace_follower)
    source.write_bytes(data)
    with pytest.raises(EditRefused, match=r"Cannot verify shared formula range at Q1 Sales!D3"):
        edit_copy(source, output, sha256(data).hexdigest(), [CHANGE])
    assert source.read_bytes() == data and not output.exists()


def test_unsupported_shared_precedent_names_the_formula_that_failed(shared_sales: bytes) -> None:
    def indirect(sheet: Any) -> None:
        link = etree.Element(S + "f")
        link.text = "D2"
        _cell(sheet, "C2").insert(0, link)
        _cell(sheet, "D2").find(S + "f").text = "RAND()*B2"

    with pytest.raises(EditRefused, match="Formula unverified at Q1 Sales!D2"):
        _edit(_change(shared_sales, GRID, indirect))


def test_shared_master_cannot_hide_a_function_after_a_comment(shared_sales: bytes) -> None:
    def split(sheet: Any) -> None:
        comment = etree.Comment("split")
        _cell(sheet, "D2").find(S + "f").append(comment)
        comment.tail = "+RAND()"

    with pytest.raises(EditRefused, match="Formula unverified at Q1 Sales!D2"):
        _edit(_change(shared_sales, GRID, split))


def test_shared_formula_limit_counts_followers(
    shared_sales: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("coscribe_xlsx.package._MAX_SHARED_BYTES", len(b"B2*C2"))
    with pytest.raises(EditRefused, match="Formula unverified at Q1 Sales!D3.*limit"):
        _edit(shared_sales)


def test_bounded_anchors_include_formats_and_no_cache_as_an_input(native: bytes) -> None:
    index = inspect_workbook(native)
    assert index.sheets == (SHEET, "Board") and not index.cells
    assert index.revision == sha256(native).hexdigest()
    page = inspect_workbook(native, SHEET, "$B$2:H2")
    assert page.revision == index.revision and page.sheet == SHEET
    assert [c.value for c in page.cells] == [
        10,
        12,
        None,
        "same",
        True,
        "2026-01-03T00:00:00",
        None,
    ]
    assert page.cells[0].number_format == "#,##0.00" and not page.cells[0].reason
    assert page.cells[2].formula == "=B2*C2"
    assert [bool(c.reason) for c in page.cells] == [False, False, True, False, False, True, True]
    for sheet, area in (
        (None, "B2"),
        (SHEET, None),
        ("q1 sales", "B2"),
        (SHEET, "A1:A1001"),
        (SHEET, "XFE1"),
    ):
        with pytest.raises(EditRefused):
            inspect_workbook(native, sheet, area)


def test_both_sheets_and_chart_match_the_planned_values(native: bytes) -> None:
    result = _edit(native, CHANGE, CellReplacement(SHEET, "E2", "same", "=2+3"))
    assert result.revision == sha256(result.data).hexdigest() != sha256(native).hexdigest()
    assert set(result.changed_members) == {GRID, SECOND, CHART}
    assert result.receipt["requested"] == ["cell Q1 Sales!B2", "cell Q1 Sales!E2"]
    assert not result.receipt["collateral"]
    assert result.receipt["allowed_consequences"] == [
        "chart cache Board!C2 #1",
        "recalculated Board!A2",
        "recalculated Q1 Sales!D2",
        "recalculated Q1 Sales!D4",
    ]
    formula = open_workbook(BytesIO(result.data))
    assert formula[SHEET]["E2"].data_type == "s" and formula[SHEET]["E2"].value == "=2+3"
    assert formula[SHEET]["E3"].value == "same" and formula[SHEET]["D2"].value == "=B2*C2"
    assert formula[SHEET]["B2"].number_format == "#,##0.00"
    cached = open_workbook(BytesIO(result.data), data_only=True)
    assert [cached[SHEET][a].value for a in ("B2", "D2", "D3", "D4")] == [11, 132, 500, 632]
    assert cached["Board"]["A2"].value == 634
    with ZipFile(BytesIO(result.data)) as output, ZipFile(BytesIO(native)) as before:
        assert before.namelist() == output.namelist()
        for name in set(before.namelist()) - {GRID, SECOND, CHART}:
            assert before.read(name) == output.read(name)
        root = etree.fromstring(output.read(CHART))
        assert [n.text for n in root.findall(f".//{C}pt/{C}v")] == ["132", "500"]


@pytest.mark.parametrize(
    ("address", "old", "new"),
    [
        ("E2", "same", " _x0041_\n🐟 "),
        ("E2", "same", "#REF!"),
        ("E2", "same", "0001"),
        ("E2", "same", None),
        ("F2", True, False),
        ("F2", True, 1),
        ("B4", None, -7.25),
        ("E3", "same", "2025-09-30"),
        ("E2", "same", "a" * 32767),
    ],
)
def test_literal_types_and_existing_blank(native: bytes, address: str, old: Any, new: Any) -> None:
    copy = _edit(native, CellReplacement(SHEET, address, old, new))
    assert copy.changed_members == (GRID,)
    (cell,) = inspect_workbook(copy.data, SHEET, address).cells
    assert cell.value == new and type(cell.value) is type(new)
    assert cell.formula is None and cell.reason is None


@pytest.mark.parametrize(
    ("address", "old", "new", "message"),
    [
        ("D2", 120, 1, "Formula"),
        ("A6", "Merged", "x", "merged"),
        ("A1", "Region", "x", "headings"),
        ("H2", None, 0, "existing"),
        ("G2", None, 0, "Date"),
        ("A0", 1, 2, "A1"),
        ("XFE1", None, 1, "A1"),
        ("B2", "10", 11, "mismatch"),
        ("F2", 1, False, "mismatch"),
        ("B2", 10, 10, "not change"),
        ("E2", "same", "", "null"),
        ("E2", "same", {"v": 2}, "literal"),
        ("E2", "same", "a\x00b", "character"),
        ("B2", 10, 10**16 + 1, "integer"),
        ("B2", 10, 1234567890123456, "digits"),
        ("B2", 10, float("nan"), "finite"),
        ("B2", 10, float("inf"), "finite"),
        ("E2", "same", "🐟" * 16384, "32,767"),
    ],
)
def test_exact_target_refusals(
    native: bytes, address: str, old: Any, new: Any, message: str
) -> None:
    with pytest.raises(EditRefused, match=message):
        _edit(native, CellReplacement(SHEET, address, old, new))


@pytest.mark.parametrize(
    ("kind", "value", "old"),
    [("b", "2", True), ("str", "cached", "cached"), ("n", None, None)],
)
def test_raw_input_type_must_agree_with_the_value_reader(
    native: bytes, kind: str, value: str | None, old: Any
) -> None:
    def change(sheet: Any) -> None:
        node = _cell(sheet, "E2")
        node.set("t", kind)
        if value is not None:
            del node[:]
            etree.SubElement(node, S + "v").text = value

    data = _change(native, GRID, change)
    with pytest.raises(EditRefused, match="input type"):
        _edit(data, CellReplacement(SHEET, "E2", old, "replacement"))


def test_batch_is_bound_once_before_any_publication(native: bytes, tmp_path: Path) -> None:
    path = tmp_path / "original.xlsx"
    output = tmp_path / "copy.xlsx"
    path.write_bytes(native)
    revision = inspect_file(path).revision
    for ops, error in [
        ([CHANGE, CellReplacement(SHEET, "$b$2", 10, 9)], "Duplicate"),
        ([CHANGE, CellReplacement("Missing", "B2", 1, 2)], "Worksheet"),
        ([CHANGE] * 101, "100"),
        ([], "100"),
    ]:
        with pytest.raises(EditRefused, match=error):
            edit_copy(path, output, revision, ops)
        assert not output.exists()
    assert path.read_bytes() == native
    path.write_bytes(_change(native, GRID, _cache("C3", "26")))
    with pytest.raises(StaleRevision):
        edit_copy(path, output, revision, [CHANGE])
    assert not output.exists()
    path.write_bytes(native)
    copy = edit_copy(path, output, revision, [CHANGE])
    assert output.read_bytes() == copy.data
    for existing in (path, output):
        with pytest.raises(FileExistsError):
            edit_copy(path, existing, revision, [CHANGE])
    assert path.read_bytes() == native and output.read_bytes() == copy.data


def test_bounds_apply_across_cells_and_include_the_old_values(native: bytes) -> None:
    def large(sheet: Any) -> None:
        for address in ("A2", "A3", "E1", "E2", "E3"):
            _cell(sheet, address).find(S + "is/" + S + "t").text = "x" * 32000

    data = _change(native, GRID, large)
    with pytest.raises(EditRefused, match="160,000"):
        inspect_workbook(data, SHEET, "A1:E3")
    assert len(inspect_workbook(data, SHEET, "A2:E2").cells) == 5
    ops = [CellReplacement(SHEET, at, "x" * 32000, "y") for at in ("A2", "A3", "E1", "E2", "E3")]
    with pytest.raises(EditRefused, match="160,000"):
        _edit(data, *ops)


def test_file_bounds_and_destination_are_checked_before_editing(
    native: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe_xlsx import file_edit, package

    source = tmp_path / "source.xlsx"
    source.write_bytes(native)
    revision = sha256(native).hexdigest()
    with pytest.raises(EditRefused, match="xlsx"):
        inspect_file(source.with_suffix(".xlsm"))
    with pytest.raises(EditRefused, match="xlsx"):
        edit_copy(source, tmp_path / "out.xls", revision, [CHANGE])
    with pytest.raises(EditRefused, match="directory"):
        edit_copy(source, tmp_path / "missing" / "out.xlsx", revision, [CHANGE])
    monkeypatch.setattr(file_edit, "MAX_XLSX_BYTES", len(native) - 1)
    monkeypatch.setattr(package, "MAX_XLSX_BYTES", len(native) - 1)
    with pytest.raises(EditRefused, match="64 MiB"):
        inspect_file(source)
    with pytest.raises(EditRefused, match="64 MiB"):
        inspect_workbook(native)
    assert source.read_bytes() == native and list(tmp_path.iterdir()) == [source]


def _protected_range(sheet: Any) -> None:
    node = etree.Element(S + "protectedRanges")
    etree.SubElement(node, S + "protectedRange", name="Budget", sqref="B2")
    sheet.find(S + "sheetData").addnext(node)


def _duplicate_cell(sheet: Any) -> None:
    item = _cell(sheet, "B2")
    item.addnext(deepcopy(item))


def _duplicate_sheet(root: Any) -> None:
    sheets = root.find(S + "sheets")
    sheets[1].set("name", SHEET.lower())


def _duplicate_point(chart: Any) -> None:
    points = list(chart.iter(C + "pt"))
    points[1].set("idx", points[0].get("idx"))


def _broken_part(data: bytes, key: str) -> bytes:
    target = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(target, "w") as dst:
        for name in src.namelist():
            dst.writestr(name, src.read(name))
        dst.writestr(key, b"<extra/>")
    return target.getvalue()


def test_workbook_type_inherited_from_default_must_be_unique(native: bytes) -> None:
    manifest = "[Content_Types].xml"

    def inherited(root: Any) -> None:
        main = root.find(f"{{*}}Override[@PartName='/{BOOK}']")
        root.find("{*}Default[@Extension='xml']").set("ContentType", main.get("ContentType"))
        root.remove(main)

    def duplicate(root: Any) -> None:
        extra = deepcopy(root.find("{*}Default[@Extension='xml']"))
        extra.set("Extension", "XML")
        root.append(extra)

    data = _change(native, manifest, inherited)
    result = _edit(data)
    assert inspect_workbook(result.data, SHEET, "B2").cells[0].value == 11
    with ZipFile(BytesIO(data)) as before, ZipFile(BytesIO(result.data)) as after:
        assert before.read(manifest) == after.read(manifest)
    with pytest.raises(EditRefused, match="one .xlsx workbook"):
        _edit(_broken_part(data, "xl/another.xml"))
    with pytest.raises(EditRefused, match="default"):
        _edit(_change(data, manifest, duplicate))


@pytest.mark.parametrize("damage", ["missing", "repeated", "wrong target", "extra worksheet"])
def test_worksheet_and_number_formats_have_unique_links(native: bytes, damage: str) -> None:
    def change(links: Any) -> None:
        table = next(n for n in links if n.get("Type").endswith("/styles"))
        grid = next(n for n in links if n.get("Type").endswith("/worksheet"))
        if damage == "missing":
            links.remove(table)
        elif damage == "wrong target":
            table.set("Target", grid.get("Target"))
        else:
            duplicate = deepcopy(grid if damage == "extra worksheet" else table)
            duplicate.set("Id", "rIdExtra")
            links.append(duplicate)

    data = _change(native, "xl/_rels/workbook.xml.rels", change)
    with pytest.raises(EditRefused, match="worksheet|style"):
        inspect_workbook(data, SHEET, "B2")


@pytest.mark.parametrize(
    ("part", "action", "reason"),
    [
        (BOOK, lambda b: b.find(S + "workbookProtection").set("lockStructure", "1"), "protected"),
        (BOOK, lambda b: b.find(S + "calcPr").set("iterate", "true"), "Iterative"),
        (
            GRID,
            lambda s: s.find(S + "sheetData").addnext(
                etree.Element(S + "sheetProtection", sheet="1")
            ),
            "protected",
        ),
        (GRID, _protected_range, "protected"),
        (GRID, lambda r: r.find(S + "sheetData")[1].set("r", "1"), "row address"),
        (GRID, lambda r: _cell(r, "B2").attrib.pop("r"), "cell address"),
        (GRID, lambda r: next(r.iter(S + "mergeCell")).set("ref", "A1:B1048576"), "250,000"),
        (GRID, lambda r: next(r.iter(S + "mergeCell")).set("ref", "A1:XFE2"), "Invalid merged"),
        (GRID, lambda r: r.append(etree.Element(S + "c", r="B2")), "outside"),
        ("_rels/.rels", lambda r: r[0].set("TargetMode", "External"), "External"),
        ("_rels/.rels", lambda r: r[0].set("Target", "absent.xml"), "missing"),
        (
            "[Content_Types].xml",
            lambda r: r[0].set(
                "ContentType", "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
            ),
            "macro",
        ),
        ("[Content_Types].xml", lambda r: r.append(deepcopy(r[-1])), "ambiguous"),
        (GRID, _duplicate_cell, "Duplicate"),
        (BOOK, _duplicate_sheet, "duplicate"),
        ("xl/_rels/workbook.xml.rels", lambda r: r[1].set("Id", r[0].get("Id")), "duplicate"),
        ("_rels/.rels", lambda r: r.append(deepcopy(r[-1])), "duplicate"),
        (GRID, lambda s: _cell(s, "B2").set("r", "B3"), "ambiguous"),
        (GRID, lambda s: _cell(s, "B2").set("cm", "2"), "metadata"),
        (GRID, lambda s: _cell(s, "B2").set("badAttribute", "PRIVATE"), "original Excel file"),
        (GRID, _cache("D3", "123"), "formula cache"),
        (GRID, _formula("D2", "D4+1"), "Circular"),
        (GRID, _formula("D2", "IFERROR(UNKNOWN(B2),0)"), "Formula unverified"),
        (GRID, _formula("D2", 'INDIRECT("B2")'), "Formula unverified"),
        (GRID, _formula("D2", "RAND()*B2"), "Formula unverified"),
        (GRID, _formula("D2", "SUMIF(A2:A3,1,B2)"), "Formula unverified"),
        (GRID, _formula("D2", "B2/0"), "Formula unverified"),
        (GRID, lambda s: _cell(s, "D2").find(S + "f").set("t", "array"), "array"),
        (CHART, _duplicate_point, "Duplicate"),
        (CHART, lambda c: next(c.iter(C + "ptCount")).set("val", "3"), "chart"),
        (CHART, lambda c: setattr(list(c.iter(C + "v"))[1], "text", "4"), "Chart value"),
    ],
)
def test_original_constraints(native: bytes, part: str, action: Any, reason: str) -> None:
    damaged = _change(native, part, action)
    with pytest.raises(EditRefused, match=reason) as error:
        _edit(damaged)
    assert "PRIVATE" not in str(error.value)


@pytest.mark.parametrize(
    "expression",
    [
        "AVERAGE(IF(B2:B3>0,B2:B3))*8",
        'SUMIFS(B:B,A:A,"<>Missing")*4',
        'SUMIFS(Expenses[Units],Expenses[Region],"<>Missing")*4',
        'SUMIF(A2:A3,"<>+1-555-1234",B2:B3)*4',
        'SUMIF(A2:A3,"<>27/12/2026",B2:B3)*4',
    ],
)
def test_unverified_conditional_result_stops_a_chart_copy(
    native: bytes, tmp_path: Path, expression: str
) -> None:
    # Each expression agrees with the saved 120 and the chart before the edit.
    # Neither cache proves the result after changing B2.
    def conditional(sheet: Any) -> None:
        formula = _cell(sheet, "D2").find(S + "f")
        formula.text = expression
        if expression.startswith("AVERAGE("):
            formula.attrib.update({"t": "array", "ref": "D2"})

    source, target = tmp_path / "original.xlsx", tmp_path / "copy.xlsx"
    data = _change(native, GRID, conditional)
    source.write_bytes(data)
    page = inspect_file(source, SHEET, "B2")
    with pytest.raises(EditRefused, match="Formula unverified at Q1 Sales!D2"):
        edit_copy(source, target, page.revision, [CHANGE])
    assert source.read_bytes() == data and not target.exists()


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("XL/workbook.xml", "Duplicate"),
        ("_xmlsignatures/sig.xml", "Signed"),
        ("xl/vbaProject.bin", "macro"),
        ("xl/../xl/workbook.xml", "Ambiguous"),
    ],
)
def test_ambiguous_parts_and_code(native: bytes, path: str, reason: str) -> None:
    with pytest.raises(EditRefused, match=reason):
        _edit(_broken_part(native, path))


def test_stale_precedent_cannot_certify_a_new_total(native: bytes) -> None:
    def stale(sheet: Any) -> None:
        rate = _cell(sheet, "C2")
        formula = etree.Element(S + "f")
        formula.text = "3*4"
        rate.insert(0, formula)
        rate.find(S + "v").text = "20"

    data = _change(native, GRID, stale)
    with pytest.raises(EditRefused, match="C2"):
        _edit(data)


@pytest.mark.parametrize(
    ("part", "action", "reason"),
    [
        (GRID, _cache("B2", "12"), "saved input"),
        (GRID, _cache("B2", "1_1"), "saved input"),
        (GRID, _cache("B2", "١١"), "saved input"),
        (GRID, _cache("C3", "7"), "Collateral"),
        (GRID, _cache("D2", "120"), "formula cache"),
        (GRID, _cache("D2", "1_32"), "formula cache"),
        (GRID, _cache("D2", "١٣٢"), "formula cache"),
        (SECOND, _cache("A2", "622"), "formula cache"),
        (GRID, _formula("D2", "B2*C2+0"), "Collateral"),
        (GRID, lambda s: _cell(s, "B2").set("s", "0"), "Collateral"),
        (GRID, lambda s: s.find(S + "sheetData")[1].set("hidden", "1"), "Collateral"),
        (CHART, lambda c: setattr(next(c.iter(C + "v")), "text", "120"), "Chart value"),
        (CHART, lambda c: setattr(next(c.iter(C + "v")), "text", "1_32"), "Chart value"),
        (CHART, lambda c: setattr(next(c.iter(C + "v")), "text", "١٣٢"), "Chart value"),
        (CHART, lambda c: next(c.iter(C + "barDir")).set("val", "bar"), "Collateral"),
        (CHART, lambda c: next(c.iter(f"{{{C14}}}style")).set("val", "103"), "Collateral"),
        (BOOK, lambda b: next(b.iter(f"{{{X15}}}workbookPr")).clear(), "Collateral"),
        (BOOK, lambda b: b.find(S + "calcPr").set("calcId", "99"), "Collateral"),
        (SECOND, lambda s: s.set("badAttribute", "PRIVATE"), "edited Excel copy"),
    ],
)
def test_corrupt_staging_is_never_published(
    excel_markup: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    part: str,
    action: Any,
    reason: str,
) -> None:
    write = CellPatch.save

    def inject(self: CellPatch, target: Path) -> Any:
        report = write(self, target)
        target.write_bytes(_change(target.read_bytes(), part, action))
        return report

    monkeypatch.setattr(CellPatch, "save", inject)
    source = tmp_path / "original.xlsx"
    source.write_bytes(excel_markup)
    with pytest.raises(EditRefused, match=reason):
        edit_copy(source, tmp_path / "copy.xlsx", sha256(excel_markup).hexdigest(), [CHANGE])
    assert source.read_bytes() == excel_markup and list(tmp_path.iterdir()) == [source]


def test_source_race_withdraws_only_our_copy(
    native: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "original.xlsx"
    output = tmp_path / "copy.xlsx"
    source.write_bytes(native)
    changed = _change(native, GRID, _cache("C3", "29"))
    link = os.link

    def concurrent(stage: Path, target: Path) -> None:
        link(stage, target)
        source.write_bytes(changed)

    monkeypatch.setattr(os, "link", concurrent)
    with pytest.raises(StaleRevision):
        edit_copy(source, output, sha256(native).hexdigest(), [CHANGE])
    assert not output.exists() and source.read_bytes() == changed


@pytest.mark.parametrize("timing", ["before withdrawal", "during withdrawal", "third writer"])
def test_a_racing_writer_keeps_its_file_when_the_source_changes(
    native: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, timing: str
) -> None:
    source, output = tmp_path / "original.xlsx", tmp_path / "out.xlsx"
    source.write_bytes(native)
    competing = tmp_path / "competing"
    competing.write_bytes(b"second writer")
    link, replace = os.link, os.replace

    def publish(stage: Path, path: Path, **kwargs: Any) -> None:
        link(stage, path, **kwargs)
        if path == output and stage.name == "copy.xlsx":
            source.write_bytes(b"updated source")
            if timing == "before withdrawal":
                replace(competing, output)

    def race(path: Path, held: Path) -> None:
        if path == output:
            replace(competing, output)
        replace(path, held)
        if path == output and timing == "third writer":
            output.write_bytes(b"third writer")

    monkeypatch.setattr(os, "link", publish)
    monkeypatch.setattr(os, "replace", race)
    with pytest.raises(StaleRevision) as error:
        edit_copy(source, output, sha256(native).hexdigest(), [CHANGE])
    assert source.read_bytes() == b"updated source"
    if timing == "third writer":
        assert output.read_bytes() == b"third writer"
        (held,) = tmp_path.glob(".coscribe-recovery-*")
        assert held.name in str(error.value) and held.read_bytes() == b"second writer"
    else:
        assert output.read_bytes() == b"second writer"
        assert not list(tmp_path.glob(".coscribe-recovery-*"))


def test_input_validation_and_unmodelled_content_are_never_discarded(native: bytes) -> None:
    def constrained(sheet: Any) -> None:
        rules = etree.Element(S + "dataValidations", count="1")
        rule = etree.SubElement(
            rules, S + "dataValidation", type="whole", operator="lessThan", sqref="B2"
        )
        etree.SubElement(rule, S + "formula1").text = "11"
        sheet.find(S + "mergeCells").addnext(rules)

    def extra(sheet: Any) -> None:
        _cell(sheet, "B2").find(S + "v").append(etree.Comment("do not delete"))

    for make, reason in [(constrained, "validation"), (extra, "extra content")]:
        data = _change(native, GRID, make)
        (item,) = inspect_workbook(data, SHEET, "B2").cells
        assert item.reason and reason in item.reason
        with pytest.raises(EditRefused, match=reason):
            _edit(data)


def test_excel_extended_validation_survives_an_edit_outside_its_ranges(native: bytes) -> None:
    x14 = "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}"
    xm = "{http://schemas.microsoft.com/office/excel/2006/main}"

    def constrained(sheet: Any) -> None:
        extensions = etree.SubElement(sheet, S + "extLst")
        ext = etree.SubElement(extensions, S + "ext", uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}")
        rules = etree.SubElement(ext, x14 + "dataValidations", count="1")
        rule = etree.SubElement(rules, x14 + "dataValidation", type="list")
        etree.SubElement(etree.SubElement(rule, x14 + "formula1"), xm + "f").text = '"10,20"'
        etree.SubElement(rule, xm + "sqref").text = "B2:B3 F2"

    data = _change(native, GRID, constrained)
    with pytest.warns(UserWarning, match="Data Validation extension"):
        for at in ("B2", "B3", "F2"):
            assert "validation" in str(inspect_workbook(data, SHEET, at).cells[0].reason)
        with pytest.raises(EditRefused, match="validation"):
            _edit(data)
        other = _edit(data, CellReplacement(SHEET, "E2", "same", "different"))
        assert "validation" in str(inspect_workbook(other.data, SHEET, "B2").cells[0].reason)
    invalid = _change(data, GRID, lambda s: setattr(next(s.iter(xm + "sqref")), "text", ""))
    with pytest.raises(EditRefused, match="validation"):
        _edit(invalid)


@pytest.mark.parametrize(
    ("uri", "name"),
    [
        ("{05C60535-1F16-4fd2-B633-F4F36F0B64E0}", "sparklineGroups"),
        ("{78C0D931-6437-407d-A8EE-F0AAD7539E65}", "conditionalFormattings"),
    ],
)
def test_unverified_excel_extensions_are_refused_in_the_original(
    native: bytes, uri: str, name: str
) -> None:
    def extended(sheet: Any) -> None:
        ext = etree.SubElement(etree.SubElement(sheet, S + "extLst"), S + "ext", uri=uri)
        etree.SubElement(
            ext, "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}" + name
        )

    data = _change(native, SECOND, extended)
    with pytest.raises(EditRefused, match="original Excel file.*worksheet extension"):
        _edit(data)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("MIN(B2:C3)", 11),
        ("MAX(B2:C3)", 25),
        ("COUNT(B2:B3)", 2),
        ("SUM(B2:B4)", 31),
        ("AVERAGE(B2:B3)", 15.5),
        ("((B2+3)*2-1)/3", 9),
        ("-B2 + 4*2", -3),
        ("(B2-11)*1E-200", 0),
        ("(B2-10)*1E-307", 1e-307),
    ],
)
def test_arithmetic_and_numeric_ranges_are_checked_against_inputs(
    native: bytes, text: str, expected: float
) -> None:
    data = _change(native, GRID, _formula("D4", text))
    result = _edit(data)
    observed = open_workbook(BytesIO(result.data), data_only=True)
    assert observed[SHEET]["D4"].value == expected
    assert observed["Board"]["A2"].value == expected + 2


@pytest.mark.parametrize(
    ("value", "expression", "old"),
    [
        (2e-110, "B4*1E-200", "0"),
        (-2e-110, "B4*1E-200", "0"),
        (2e-110, "B4*1E-200+1", "1"),
        (2e110, "B4*1E200", "0"),
    ],
)
def test_out_of_range_calculations_are_refused_even_when_the_cache_matches(
    native: bytes, value: float, expression: str, old: str
) -> None:
    data = _change(native, SECOND, _formula("A2", f"'Q1 Sales'!{expression}"))
    data = _change(data, SECOND, _cache("A2", old))
    with pytest.raises(EditRefused, match="Formula unverified at Board!A2.*Excel's range"):
        _edit(data, CellReplacement(SHEET, "B4", None, value))


def test_ambiguous_stored_numbers_are_not_anchors_or_precedents(native: bytes) -> None:
    # Python accepts separators here, but another spreadsheet reader stops at the first one.
    data = _change(native, GRID, _cache("C2", "1_2"))
    (cell,) = inspect_workbook(data, SHEET, "C2").cells
    assert cell.reason and "number" in cell.reason
    with pytest.raises(EditRefused, match="Q1 Sales!C2.*number"):
        _edit(data, CellReplacement(SHEET, "C2", 12, 14))
    with pytest.raises(EditRefused, match="Formula unverified at Q1 Sales!D2.*number"):
        _edit(data)


def test_chart_source_is_checked_before_the_reader_can_normalize_it(native: bytes) -> None:
    def numbers(grid: Any) -> None:
        for at, text in [("F2", "120"), ("F3", "5_00")]:
            _cell(grid, at).set("t", "n")
            _cache(at, text)(grid)

    def series(chart: Any) -> None:
        next(chart.iter(C + "f")).text = "'Q1 Sales'!$F$2:$F$3"

    data = _change(_change(native, GRID, numbers), CHART, series)
    with pytest.raises(EditRefused, match="Chart.*Q1 Sales!F3"):
        _edit(data, CellReplacement(SHEET, "F2", 120, 121))


def test_missing_affected_results_are_filled_but_an_unrelated_one_is_not(
    native: bytes, capfd: pytest.CaptureFixture[str]
) -> None:
    def missing(at: str) -> Any:
        def drop(sheet: Any) -> None:
            node = _cell(sheet, at)
            node.remove(node.find(S + "v"))
            node.attrib.pop("t", None)

        return drop

    filled = _edit(_change(native, GRID, missing("D2")))
    assert capfd.readouterr().out == ""
    assert open_workbook(BytesIO(filled.data), data_only=True)[SHEET]["D2"].value == 132
    with pytest.raises(EditRefused, match="unrelated"):
        _edit(_change(native, GRID, missing("D3")))


def test_reject_a_racing_destination_and_never_rewrite_the_original(
    native: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.xlsx"
    output = tmp_path / "copy.xlsx"
    source.write_bytes(native)
    link = os.link

    def race(stage: Path, target: Path) -> None:
        target.write_bytes(b"another writer")
        link(stage, target)

    monkeypatch.setattr(os, "link", race)
    with pytest.raises(FileExistsError):
        edit_copy(source, output, sha256(native).hexdigest(), [CHANGE])
    assert output.read_bytes() == b"another writer"
    assert source.read_bytes() == native


@pytest.mark.parametrize("function", ["COUNT", "MIN", "AVERAGE"])
def test_a_styled_blank_must_not_count_as_a_number(native: bytes, function: str) -> None:
    # B4 holds only a number format. Treating it as zero would give counts of
    # three, a minimum of zero and an average of 31/3 instead of 2, 11 and 15.5.
    data = _change(native, GRID, _formula("D4", f"{function}(B2:B4)"))
    with pytest.raises(EditRefused, match="formula cache at Q1 Sales!D4"):
        _edit(data)
