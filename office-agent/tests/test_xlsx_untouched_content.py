"""Whatever an Excel edit does not name stays as it was, for every operation of the two write
tools and on both ways to save (batch 45 R2)."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference

from coscribe.tools.office.xlsx import build_spreadsheet_tools
from coscribe.tools.office.xlsx.blocks import OPS

SHEET = "xl/worksheets/sheet1.xml"
CHART = "xl/charts/chart1.xml"
STYLE = '<cs:chartStyle xmlns:cs="http://schemas.microsoft.com/office/drawing/2012/chartStyle"/>'
EXACT = "0.30000000000000004"
EARLIER, LATER = "45419.38232639005", "45419.38232639352"


def _parts(path: Path) -> dict[str, str]:
    with ZipFile(path) as package:
        return {name: package.read(name).decode("utf-8", "replace") for name in package.namelist()}


def _change(path: Path, *changes: tuple[str, str, str], **new: str) -> None:
    parts = _parts(path)
    for part, old, text in changes:
        now = re.sub(old, lambda _, text=text: text, parts[part], count=1, flags=re.S)
        assert now != parts[part], old
        parts[part] = now
    with ZipFile(path, "w") as package:
        for name, data in {**parts, **new}.items():
            package.writestr(name, data)


def _part_with(path: Path, folder: str, text: str) -> str:
    return next(n for n, data in _parts(path).items() if n.startswith(folder) and text in data)


@pytest.fixture
def book(tmp_path: Path) -> Path:
    """Data with what each reported bug lost, a chart and two check boxes."""
    path = tmp_path / "book.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sales"
    for row in (["Item", "Share", "At"], ["a", 0.25, 1], ["b", 0.75, 2], ["c", 0.5, 3]):
        sheet.append(row)
    for cell in ("C2", "C3"):
        sheet[cell].number_format = "yyyy-mm-dd hh:mm:ss"
    sheet["D2"] = "=C3>C2"
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=3))
    sheet.add_chart(chart, "H2")
    workbook.create_sheet("Tasks").append(["Approved"])
    workbook.create_sheet("Spare").append(["x"])
    workbook.save(path)
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(tmp_path)}
    boxes = {
        "op": "checkboxes",
        "sheet": "Tasks",
        "range": "B1:B2",
        "link": "Tasks!E1",
        "empty_cells": True,
    }
    tools["EditSpreadsheet"](path=path.name, ops=[boxes])
    with ZipFile(path) as package:
        prop = sorted(n for n in package.namelist() if n.startswith("xl/ctrlProps/"))[0]
    tasks = _part_with(path, "xl/worksheets/sheet", 'name="Check Box 1"')
    drawing = _part_with(path, "xl/drawings/vml", "Checkbox")
    _change(
        path,
        (SHEET, "<v>0.5</v>", f"<v>{EXACT}</v>"),
        (SHEET, r'(?<=r="C2" s="1")[^>]*><v>1</v>', f"><v>{EARLIER}</v>"),
        (SHEET, r'(?<=r="C3" s="1")[^>]*><v>2</v>', f"><v>{LATER}</v>"),
        (CHART, r"<c:val>|<val>", "@LABELS@"),
        (prop, "<formControlPr", '<formControlPr checked="Mixed"'),
        (drawing, "<x:NoThreeD/>", "<x:Checked>2</x:Checked><x:NoThreeD/>"),
        (tasks, 'name="Check Box 1"', 'name="ReviewApproval"'),
        (
            "[Content_Types].xml",
            "</Types>",
            '<Override PartName="/xl/charts/style1.xml" '
            'ContentType="application/vnd.ms-office.chartstyle+xml"/></Types>',
        ),
        **{
            "xl/charts/style1.xml": STYLE,
            "xl/charts/_rels/chart1.xml.rels": (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                'relationships"><Relationship Id="rId1" Type="http://schemas.microsoft.com/office/'
                '2011/relationships/chartStyle" Target="style1.xml"/></Relationships>'
            ),
        },
    )
    c = "c:" if "<c:chart" in _parts(path)[CHART] else ""
    shown = "".join(
        f'<{c}{name} val="0"/>'
        for name in ("showLegendKey", "showCatName", "showSerName", "showPercent", "showBubbleSize")
    ).replace(f"<{c}showCatName", f'<{c}showVal val="1"/><{c}showCatName')
    label = f'<{c}dLbl><{c}idx val="0"/><{c}delete val="1"/></{c}dLbl>'
    _change(
        path,
        (CHART, "@LABELS@", f"<{c}dLbls>{label}{shown}</{c}dLbls><{c}val>"),
        (
            CHART,
            rf"(?<=<{c}val>).*?<{c}ptCount",
            f"<{c}numRef><{c}f>'Sales'!$B$2:$B$3</{c}f><{c}numCache>"
            f"<{c}formatCode>0.00%</{c}formatCode><{c}ptCount",
        ),
    )
    return path


def _write(value: Any, sheet: str = "Sales", at: str = "F9", **block: Any) -> dict[str, Any]:
    return {"blocks": [{"sheet": sheet, "at": at, "rows": [[value]], **block}], "overwrite": True}


# One call for each way to write a cell.
WRITES = {
    "a text": _write("note"),
    "a text in place of one": _write("d", at="A4"),
    "a formula": _write("=B2*2"),
    "a formula in place of a value": _write("=1+1", at="A4"),
    "a style": _write({"v": "d", "s": {"bold": True, "num": "0.00", "fill": "FFEE00"}}),
    "a date": _write("2026-12-23"),
    "a comment": _write({"v": "x", "note": "why"}),
    "a copied row": _write("x", at="A9", like_row=2),
    "a copied cell": _write(5, at="D9", like="C2"),
    "a filled column": _write("=ROW()", fill_down_to=12),
    "a new sheet": _write("x", sheet="Added", at="A1"),
    "the spare sheet": _write("y", sheet="Spare", at="A1"),
}
# One call for each operation of EditSpreadsheet.
EDITS: dict[str, dict[str, Any]] = {
    "add_sheet": {"name": "Added"},
    "rename_sheet": {"sheet": "Spare", "name": "Other"},
    "delete_sheet": {"sheet": "Spare"},
    "tab_color": {"sheet": "Sales", "color": "FF0000"},
    "cols": {"sheet": "Sales", "cols": "F", "width": 30},
    "rows": {"sheet": "Sales", "rows": "10", "height": 40},
    "freeze": {"sheet": "Sales", "at": "A2"},
    "merge": {"sheet": "Sales", "range": "A10:B10"},
    "chart": {"sheet": "Sales", "kind": "bar", "source": "A1:B3", "at": "H30"},
    "conditional": {
        "sheet": "Sales",
        "range": "B2:B4",
        "rule": "cell",
        "operator": "greaterThan",
        "values": [0.4],
        "fill": "FFEE00",
    },
    "validation": {"sheet": "Sales", "range": "F2", "list": ["a", "b"]},
    "print": {"sheet": "Sales", "landscape": True},
    "name": {"name": "Shares", "ref": "Sales!$B$2:$B$3"},
    "checkboxes": {"sheet": "Tasks", "range": "B4", "link": "Tasks!E4", "empty_cells": True},
}


def test_every_operation_is_covered() -> None:
    # The chart that `delete_chart` removes is the one this file looks after.
    assert set(EDITS) | {"delete_chart"} == set(OPS)


def _calls() -> list[Any]:
    writes = [pytest.param("WriteCells", call, id=name) for name, call in WRITES.items()]
    return writes + [
        pytest.param("EditSpreadsheet", {"ops": [{"op": op, **fields}]}, id=op)
        for op, fields in EDITS.items()
    ]


@pytest.fixture(params=["patched where possible", "rebuilt"])
def way(request: pytest.FixtureRequest) -> None:
    if request.param == "rebuilt":
        request.getfixturevalue("workbook_rebuild")


@pytest.mark.usefixtures("way")
@pytest.mark.parametrize(("tool", "call"), _calls())
def test_untouched_content_stays(book: Path, tool: str, call: dict[str, Any]) -> None:
    before = _parts(book)
    tools: dict[str, Callable[..., dict[str, Any]]] = {
        made.__name__: made for made in build_spreadsheet_tools(book.parent)
    }
    result = tools[tool](path=book.name, **call)
    assert not result["saved_as_copy"], result["lost_if_saved_over_original"]
    assert not result["receipt"]["collateral"]
    after = _parts(book)

    # Bugs 43 and 335: each number keeps the value the file had, and so does what compares them.
    for exact in (EARLIER, LATER, EXACT):
        assert f"<v>{exact}</v>" in after[SHEET], exact
    assert load_workbook(book, data_only=True)["Sales"]["D2"].value is True

    # Bugs 192 and 198: the chart with its hidden label, the format of its numbers and its style.
    chart = after[_part_with(book, "xl/charts/chart", "0.00%")]
    assert re.search(r'<(c:)?idx val="0"/><(c:)?delete val="1"/>', chart)
    assert STYLE in after.values()
    if tool == "WriteCells":
        assert chart == before[CHART]

    # Bugs 158 and 160: the check box with its third state and the name it was given.
    assert 'name="ReviewApproval"' in after[_part_with(book, "xl/worksheets/sheet", "<control ")]
    assert "<x:Checked>2</x:Checked>" in after[_part_with(book, "xl/drawings/vml", "Checkbox")]
    assert _part_with(book, "xl/ctrlProps/", 'checked="Mixed"')


def test_check_boxes_on_another_sheet_do_not_send_an_edit_to_the_rebuild(
    book: Path, request: pytest.FixtureRequest
) -> None:
    """Their links name no sheet, `$E$1`, which is the sheet they are on."""
    request.getfixturevalue("no_rebuild")
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(book.parent)}
    tools["WriteCells"](path=book.name, **_write("=B2*2", at="E1"))
    assert load_workbook(book)["Sales"]["E1"].value == "=B2*2"


def test_a_check_box_that_shows_the_written_cell_needs_the_rebuild(
    book: Path, request: pytest.FixtureRequest
) -> None:
    request.getfixturevalue("no_rebuild")
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(book.parent)}
    with pytest.raises(pytest.fail.Exception, match="rebuilt"):
        tools["WriteCells"](path=book.name, **_write(True, sheet="Tasks", at="E1"))


@pytest.mark.parametrize("cells", ["B1", "B2", "B5"], ids=["first", "second", "another cell"])
def test_check_boxes_keep_their_names_and_a_new_one_gets_a_free_name(
    book: Path, cells: str
) -> None:
    part = _part_with(book, "xl/worksheets/sheet", "<control ")
    _change(book, (part, 'name="Check Box 2"', 'name="Check Box 3"'))
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(book.parent)}
    op = {"op": "checkboxes", "sheet": "Tasks", "range": cells, "link": "Tasks!G1"}
    for _ in range(2):
        tools["EditSpreadsheet"](path=book.name, ops=[{**op, "empty_cells": True}])
    sheet = _parts(book)[_part_with(book, "xl/worksheets/sheet", "<control ")]
    names = re.findall(r'<control [^>]*name="([^"]*)"', sheet)
    expected = {"ReviewApproval", "Check Box 3"} | ({"Check Box 1"} if cells == "B5" else set())
    assert sorted(names) == sorted(expected)
