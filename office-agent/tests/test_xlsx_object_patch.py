"""`EditSpreadsheet` writes sheets, charts and settings into the file's own parts (decision 0098),
and they mean what the rebuild gives them."""

import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_xlsx import open_workbook, snapshot
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Border, Side

from coscribe.tools.office.xlsx import build, build_spreadsheet_tools

SHEET, BOOK, TYPES = "xl/worksheets/sheet1.xml", "xl/workbook.xml", "[Content_Types].xml"
CHART = {"op": "chart", "sheet": "Sales", "kind": "column", "source": "A1:B4", "at": "F2"}
TITLE = "<is><r><rPr><b/></rPr><t>Net</t></r><r><t> sales</t></r></is>"


def _parts(path: Path) -> dict[str, bytes]:
    with ZipFile(path) as package:
        return {name: package.read(name) for name in package.namelist()}


def _put(path: Path, *changes: tuple[str, str, str], **new: str) -> None:
    parts = _parts(path)
    for part, old, text in changes:
        was = parts[part].decode()
        now = re.sub(old, lambda _, text=text: text, was, count=1, flags=re.S)
        assert now != was, old
        parts[part] = now.encode()
    with ZipFile(path, "w") as package:
        for name, data in {**parts, **new}.items():
            package.writestr(name, data)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    """A chart, a name, widths in a run, and what a rebuild loses: mixed text and a header."""
    path = tmp_path / "book.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales"
    for row in (["Item", "Value", "Double"], ["a", 1, "=B2*2"], ["b", 2, "=B3*2"], ["c", 3, 9]):
        sheet.append(row)
    side = Side(style="thin")
    sheet["A6"].border = Border(left=side, right=side, top=side, bottom=side)
    sheet.column_dimensions.group("B", "E", outline_level=1)
    sheet.column_dimensions["B"].width = 20
    book.create_sheet("Archive").append([5])
    book["Archive"].print_area = "A1:B2"
    book.save(path)
    build.recalculate_workbook(path)
    _edit(path, {**CHART, "at": "J2"})
    _put(
        path,
        (SHEET, r'<c r="A1"[^>]*>.*?</c>', f'<c r="A1" t="inlineStr">{TITLE}</c>'),
        (
            SHEET,
            r"<drawing",
            "<headerFooter><oddHeader>&amp;Zkept</oddHeader></headerFooter><drawing",
        ),
        ("xl/_rels/workbook.xml.rels", "</Relationships>", _custom_xml()),
        **{"customXml/item1.xml": "<own>kept</own>"},
    )
    return path


def _custom_xml() -> str:
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/customXml"
    return f'<Relationship Id="own" Type="{kind}" Target="/customXml/item1.xml"/></Relationships>'


def _edit(path: Path, *ops: dict[str, Any]) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    return tools["EditSpreadsheet"](path=path.name, ops=list(ops))


def _rule(**more: Any) -> dict[str, Any]:
    return {"op": "conditional", "sheet": "Sales", "range": "B2:B4", **more}


OPS: list[list[dict[str, Any]]] = [
    [{"op": "add_sheet", "name": "Q & A", "tab_color": "00B050"}],
    [{"op": "add_sheet", "name": "First", "index": 0}],
    [{"op": "tab_color", "sheet": "Sales", "color": "FF0000"}],
    [{"op": "cols", "sheet": "Sales", "cols": "C:D", "width": 30}],
    [{"op": "cols", "sheet": "Sales", "cols": "A:H", "hidden": True}],
    [{"op": "rows", "sheet": "Sales", "rows": "2:9", "height": 31.5, "hidden": True}],
    [{"op": "freeze", "sheet": "Sales", "at": "B2"}],
    [{"op": "freeze", "sheet": "Sales", "at": "A3"}, {"op": "freeze", "sheet": "Sales"}],
    [{"op": "merge", "sheet": "Sales", "range": "A6:C7"}],
    [
        {"op": "merge", "sheet": "Sales", "range": "A9:C9"},
        {"op": "merge", "sheet": "Sales", "range": "A9:C9", "undo": True},
    ],
    [_rule(rule="color_scale"), _rule(rule="cell", values=[2], fill="FFC7CE")],
    [_rule(rule="data_bar"), _rule(rule="formula", formula="=B2>1", color="9C0006")],
    [{"op": "validation", "sheet": "Sales", "range": "D2:D4", "list": ["x", "y"]}],
    [
        {
            "op": "print",
            "sheet": "Archive",
            "landscape": True,
            "fit_width": 1,
            "repeat_rows": "1:1",
            "area": "A1:C9",
        }
    ],
    [{"op": "name", "name": "Rate", "ref": "=Sales!$B$2"}],
    [CHART],
    [{**CHART, "at": "J2", "kind": "line", "title": "Again"}],
    [{**CHART, "source": "A1:C4", "columns": ["C"], "kind": "pie", "labels": True}],
    [{"op": "delete_chart", "sheet": "Sales", "at": "J2"}],
    [{"op": "add_sheet", "name": "Plot"}, {**CHART, "sheet": "Plot", "source": "Sales!A1:B4"}],
]


@pytest.mark.parametrize("ops", OPS, ids=lambda ops: "-".join(op["op"] for op in ops))
def test_an_operation_means_what_the_rebuild_makes_of_it(
    path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ops: list[dict[str, Any]]
) -> None:
    before = _parts(path)
    other = tmp_path / "rebuilt" / path.name
    other.parent.mkdir()
    shutil.copyfile(path, other)
    with monkeypatch.context() as patched:
        patched.setattr(build, "_save", lambda *_, **__: pytest.fail("rebuilt"))
        report = _edit(path, *ops)
    assert report["saved_as_copy"] is False and report["receipt"]["collateral"] == []
    after = _parts(path)
    if (sheet := after[SHEET]) != before[SHEET]:
        assert TITLE.encode() in sheet and b"&amp;Zkept" in sheet
    assert after["customXml/item1.xml"] == b"<own>kept</own>"
    assert after["xl/worksheets/sheet2.xml"] == before["xl/worksheets/sheet2.xml"] or any(
        op.get("sheet") == "Archive" for op in ops
    )

    with monkeypatch.context() as patched:
        patched.setattr(build, "_patch_objects", lambda *_: None)
        rebuilt = Path(_edit(other, *ops)["path"])
        rebuilt = rebuilt if rebuilt.is_absolute() else other.parent / rebuilt
    ours, theirs = (snapshot(file, open_workbook(str(file))) for file in (path, rebuilt))
    different = {key for key in ours.keys() | theirs.keys() if ours.get(key) != theirs.get(key)}
    # What a rebuild drops, and what it says of its own accord.
    lost = {
        ("Sales", "rich text", "A1"),
        ("Sales", "setting", "headerFooter"),
        ("", "related", "customXml"),
    }
    if any("index" in op for op in ops):
        lost.add(("", "active sheet", ""))
    assert different - lost == set()


@pytest.mark.usefixtures("no_rebuild")
def test_a_chart_leaves_every_other_part_as_it_is(path: Path) -> None:
    before = _parts(path)
    _edit(path, {**CHART, "source": "A1:C4", "columns": ["C"]})
    after = _parts(path)
    changed = {name for name in before if before[name] != after[name]}
    assert changed == {TYPES, "xl/drawings/drawing1.xml", "xl/drawings/_rels/drawing1.xml.rels"}
    assert after.keys() - before.keys() == {"xl/charts/chart2.xml"}
    # The points of cells with a formula are in the chart too.
    assert re.findall(rb"<(?:\w+:)?v>([^<]+)</(?:\w+:)?v>", after["xl/charts/chart2.xml"])[-3:] == [
        b"2",
        b"4",
        b"9",
    ]
    ids = re.findall(rb'cNvPr id="(\d+)"', after["xl/drawings/drawing1.xml"])
    assert len(ids) == len(set(ids)) == 2


@pytest.mark.usefixtures("no_rebuild")
def test_a_chart_in_the_place_of_another_takes_its_parts_out(path: Path) -> None:
    kind = "http://schemas.microsoft.com/office/2011/relationships/chartStyle"
    _put(
        path,
        (
            TYPES,
            "</Types>",
            '<Override PartName="/xl/charts/style1.xml" ContentType="a/b"/></Types>',
        ),
        **{
            "xl/charts/style1.xml": "<style/>",
            "xl/charts/_rels/chart1.xml.rels": (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                f'relationships"><Relationship Id="rId1" Type="{kind}" Target="style1.xml"/>'
                "</Relationships>"
            ),
        },
    )
    _edit(path, {**CHART, "at": "J2"})
    after = _parts(path)
    assert [name for name in after if name.startswith("xl/charts/")] == ["xl/charts/chart1.xml"]
    assert b"style1" not in after[TYPES] and after[TYPES].count(b"chart1.xml") == 1
    assert len(load_workbook(path)["Sales"]._charts) == 1


@pytest.mark.usefixtures("no_rebuild")
def test_a_sheet_put_first_takes_the_places_of_the_others_along(path: Path) -> None:
    _put(path, (BOOK, r'activeTab="0"', 'activeTab="1"'))
    _edit(path, {"op": "add_sheet", "name": "First", "index": 0})
    book = load_workbook(path)
    assert book.sheetnames == ["First", "Sales", "Archive"]
    assert book.active.title == "Archive"
    assert book["Archive"].print_area == "'Archive'!$A$1:$B$2"


def test_merged_cells_take_a_border_on_one_side_along(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = load_workbook(path)
    book["Archive"]["A5"].border = Border(bottom=Side(style="thin"))
    book.save(path)
    build.recalculate_workbook(path)
    monkeypatch.setattr(build, "_save", lambda *_, **__: pytest.fail("rebuilt"))
    _edit(path, {"op": "merge", "sheet": "Archive", "range": "A5:B5"})
    parts = _parts(path)
    _edit(path, {"op": "merge", "sheet": "Archive", "range": "D5:E5"})
    # Cells without a border get no look.
    assert _parts(path)["xl/styles.xml"].count(b"<xf ") == parts["xl/styles.xml"].count(b"<xf ")
    _edit(path, {"op": "merge", "sheet": "Archive", "range": "A5:B5", "undo": True})
    assert load_workbook(path)["Archive"]["B5"].border.bottom.style == "thin"


def _hidden_total(path: Path) -> None:
    _put(path, (SHEET, r"<f>B2\*2</f>", "<f>SUBTOTAL(109,B2:B4)</f>"))


def _asks(path: Path) -> None:
    _put(path, (SHEET, r"<f>B2\*2</f>", '<f>IFERROR(INDIRECT("Ne"&amp;"w!A1"),42)</f>'))


def _used_print_area(path: Path) -> None:
    _put(path, (SHEET, r"<f>B2\*2</f>", "<f>IFERROR(SUM(Print_Area),2)</f>"))


def _used_name(path: Path) -> None:
    _put(path, (SHEET, r"<f>B2\*2</f>", "<f>IFERROR(rate,2)</f>"))


@pytest.mark.parametrize(
    ("prepare", "op"),
    [
        (_hidden_total, {"op": "rows", "sheet": "Sales", "rows": "2:2", "hidden": True}),
        (_asks, {"op": "add_sheet", "name": "New"}),
        (_asks, {"op": "name", "name": "Rate", "ref": "Sales!$B$2"}),
        (_asks, {"op": "print", "sheet": "Sales", "area": "A1:B3"}),
        (_used_print_area, {"op": "print", "sheet": "Sales", "area": "A1:B3"}),
        (_used_name, {"op": "name", "name": "Rate", "ref": "Sales!$B$2"}),
        (lambda path: None, {"op": "merge", "sheet": "Sales", "range": "A2:B2"}),
    ],
)
def test_an_operation_that_can_change_a_value_is_rebuilt(
    path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepare: Callable[[Path], None],
    op: dict[str, Any],
) -> None:
    prepare(path)
    saves = []
    save = build._save
    monkeypatch.setattr(build, "_save", lambda *a, **k: saves.append(1) or save(*a, **k))
    _edit(path, op)
    assert saves == [1]


@pytest.mark.parametrize(
    "op",
    [
        {"op": "add_sheet", "name": "New"},
        {"op": "rename_sheet", "sheet": "Archive", "name": "New"},
        {"op": "delete_sheet", "sheet": "Archive"},
        None,
    ],
)
def test_a_locked_structure_keeps_its_sheets(path: Path, op: dict[str, Any] | None) -> None:
    _put(path, (BOOK, "<workbookProtection ?/>", '<workbookProtection lockStructure="1"/>'))
    before = path.read_bytes()
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    with pytest.raises(ValueError, match="structure of this workbook is locked"):
        if op:
            _edit(path, op)
        else:
            tools["WriteCells"](path=path.name, blocks=[{"sheet": "New", "rows": [[1]]}])
    assert path.read_bytes() == before
    tools["WriteCells"](path=path.name, blocks=[{"sheet": "Archive", "at": "C1", "rows": [[1]]}])
    _edit(path, {"op": "tab_color", "sheet": "Archive", "color": "FF0000"})
    assert load_workbook(path).security.lockStructure is True
