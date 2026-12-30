"""A new value for an existing cell changes the parts it affects and no other byte (batch 43 B1)."""

import datetime as dt
import re
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table

from coscribe.tools.office.xlsx import affected, build, build_spreadsheet_tools

SHEET = "xl/worksheets/sheet1.xml"
OTHER = "xl/worksheets/sheet2.xml"
Change = tuple[str, str, str]


def _parts(path: Path) -> dict[str, bytes]:
    with ZipFile(path) as package:
        return {name: package.read(name) for name in package.namelist()}


def _put(path: Path, *changes: Change, **new: str) -> None:
    parts = _parts(path)
    for part, old, text in changes:
        was = parts[part].decode()
        now = re.sub(old, lambda _, text=text: text, was, count=1, flags=re.S)
        assert now != was, old
        parts[part] = now.encode()
    with ZipFile(path, "w") as package:
        for name, data in parts.items():
            package.writestr(name, data)
        for name, text in new.items():
            package.writestr(name, text)


def _cell(address: str, inside: str, kind: str = "") -> Change:
    shape = f' t="{kind}"' if kind else ""
    return SHEET, rf'<c r="{address}"[^>]*?(/>|>.*?</c>)', f'<c r="{address}"{shape}>{inside}</c>'


def _book(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales"
    sheet.append(["Label", 2, 3, "=B1*2", "=D1+C1"])
    sheet.append(["Other", 5, 7, "=B2*2", '=IF(D2>9,"high","low")'])
    book.create_sheet("Archive").append(["00127", 0.5, "=Sales!C2*2"])
    book.save(path)
    _put(
        path,
        _cell("D1", "<f>B1*2</f><v>4</v>"),
        _cell("E1", "<f>D1+C1</f><v>7</v>"),
        _cell("D2", "<f>B2*2</f><v>10</v>"),
        _cell("E2", '<f>IF(D2>9,"high","low")</f><v>high</v>', "str"),
        (
            OTHER,
            r"<f>Sales!C2\*2</f><v></v>|<f>Sales!C2\*2</f><v\s*/>",
            "<f>Sales!C2*2</f><v>14</v>",
        ),
    )


def _write(path: Path, at: str, value: Any, sheet: str = "Sales") -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    block = {"sheet": sheet, "at": at, "rows": [[value]]}
    return tools["WriteCells"](path=path.name, blocks=[block], overwrite=True)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    _book(tmp_path / "sales.xlsx")
    return tmp_path / "sales.xlsx"


@pytest.mark.usefixtures("no_rebuild")
@pytest.mark.parametrize(
    "special",
    [
        pytest.param(_cell("C1", "<v>0.30000000000000004</v>"), id="bug 43, exact number"),
        pytest.param(_cell("E1", "<f>ZZTESTFAKE(B1)</f><v>2</v>"), id="bug 44, unknown function"),
        pytest.param(
            (
                SHEET,
                "</sheetData>",
                '</sheetData><cellWatches><cellWatch r="B1"/></cellWatches><ignoredErrors>'
                '<ignoredError sqref="B1" numberStoredAsText="1"/></ignoredErrors>',
            ),
            id="bug 65, watched cells and ignored errors",
        ),
        pytest.param(_cell("C2", "<is><t/></is>", "inlineStr"), id="empty text"),
        pytest.param(
            _cell("C2", "<is><r><rPr><b/></rPr><t>Net</t></r><r><t> sum</t></r></is>", "inlineStr"),
            id="partly bold text",
        ),
    ],
)
def test_what_the_rebuild_loses_stays_when_a_label_changes(path: Path, special: Change) -> None:
    _put(path, special)
    before = _parts(path)
    result = _write(path, "A1", "Edited")
    after = _parts(path)
    assert not result["saved_as_copy"]
    assert result["receipt"]["requested"] == ["cell Sales!A1"]
    assert result["receipt"]["collateral"] == []
    assert {name for name in before if before[name] != after[name]} == {SHEET}
    assert before.keys() == after.keys()
    assert special[2].split("</sheetData>")[-1] in after[SHEET].decode()
    assert load_workbook(path)["Sales"]["A1"].value == "Edited"


@pytest.mark.usefixtures("no_rebuild")
def test_only_the_formulas_the_new_number_reaches_get_a_new_value(path: Path) -> None:
    # A saved value the calculator would not give, to see that nobody touches it.
    _put(path, _cell("D2", "<f>B2*2</f><v>10.5</v>"))
    before = _parts(path)
    result = _write(path, "B1", 10)
    assert result["receipt"]["allowed_consequences"] == [
        "recalculated Sales!D1",
        "recalculated Sales!E1",
    ]
    after = _parts(path)
    assert {name for name in before if before[name] != after[name]} == {SHEET}
    sheet = load_workbook(path, data_only=True)["Sales"]
    assert [sheet[at].value for at in ("D1", "E1", "D2", "E2")] == [20, 23, 10.5, "high"]


@pytest.mark.usefixtures("no_rebuild")
def test_an_input_the_calculator_does_not_know_keeps_its_saved_value(path: Path) -> None:
    _put(path, _cell("D1", "<f>ZZTESTFAKE(B2)</f><v>40</v>"))
    result = _write(path, "C1", 5)
    assert load_workbook(path, data_only=True)["Sales"]["E1"].value == 45
    # An add-in can read cells that its call does not name, so the kept result is named.
    assert result["recalc"]["unchanged"] == ["Sales!D1"]


@pytest.mark.parametrize(
    ("formula", "foreign"),
    [
        ("ReadRate()", True),
        ("_xll.ReadRate(C1)", True),
        ("[1]!GetRate(C1)", True),
        ("Macro(C1)", True),
        ("SUM(C1)", False),
        ("_xlfn.XLOOKUP(1,C1:C2,D1:D2)", False),
        ("_xlfn.LET(_xlpm.f,_xlfn.LAMBDA(_xlpm.x,_xlpm.x+1),_xlpm.f(C1))", False),
    ],
)
def test_a_call_to_an_add_in_is_told_from_a_function_of_excel(formula: str, foreign: bool) -> None:
    book = Workbook()
    book.defined_names["Macro"] = DefinedName("Macro", attr_text="#N/A", function=True)
    references = affected.References(book)
    references.read(formula, ("Sheet", 9, 9))
    assert references.foreign == ({("Sheet", 9, 9)} if foreign else set())


def test_a_new_input_of_an_unknown_function_is_still_refused(path: Path) -> None:
    _put(path, _cell("D1", "<f>ZZTESTFAKE(B1)</f><v>40</v>"))
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified at Sales!"):
        _write(path, "B1", 5)
    assert path.read_bytes() == before


@pytest.mark.usefixtures("no_rebuild")
def test_a_shared_formula_is_worked_out_where_it_only_points_to_the_first_cell(path: Path) -> None:
    _put(
        path,
        _cell("D1", '<f t="shared" ref="D1:D2" si="0">B1*2</f><v>4</v>'),
        _cell("D2", '<f t="shared" si="0"/><v>10</v>'),
    )
    _write(path, "B2", 1)
    assert '<f t="shared" si="0"/>' in _parts(path)[SHEET].decode()
    sheet = load_workbook(path, data_only=True)["Sales"]
    assert [sheet[at].value for at in ("D1", "D2", "E2")] == [4, 2, "low"]


@pytest.mark.usefixtures("no_rebuild")
@pytest.mark.parametrize(
    ("value", "stored", "shown"),
    [
        (True, 't="b"', True),
        (0.1, "<v>0.1</v>", 0.1),
        ("a < b\n ", "inlineStr", "a < b\n "),
        (None, 'r="B1"/>', None),
        ({"v": "=not a formula", "text": True}, "inlineStr", "=not a formula"),
    ],
)
def test_each_kind_of_value_reads_back(path: Path, value: Any, stored: str, shown: Any) -> None:
    _write(path, "B1", value)
    found = re.search(r'<c r="B1".*?(/>|</c>)', _parts(path)[SHEET].decode(), re.S)
    assert found and stored in found[0]
    assert load_workbook(path)["Sales"]["B1"].value == shown


@pytest.mark.usefixtures("no_rebuild")
def test_a_date_goes_into_a_cell_that_shows_dates(tmp_path: Path) -> None:
    path = tmp_path / "dates.xlsx"
    book = Workbook()
    book.active.append([dt.date(2026, 1, 1)])
    book.save(path)
    _write(path, "A1", "2026-12-22", sheet="Sheet")
    assert load_workbook(path).active["A1"].value == dt.datetime(2026, 12, 22)


def _chart(path: Path) -> None:
    from coscribe.tools.office.xlsx.build import modify_workbook

    book = load_workbook(path)
    for column in (2, 4):
        chart = BarChart()
        chart.add_data(Reference(book["Sales"], min_col=column, min_row=1, max_row=2))
        chart.set_categories(Reference(book["Sales"], min_col=1, min_row=1, max_row=2))
        book["Sales"].add_chart(chart, "H2" if column == 2 else "H20")
    book.save(path)
    modify_workbook(path, [{"op": "tab_color", "sheet": "Archive", "color": "FF0000"}])


def _points(path: Path, number: int) -> list[str]:
    text = _parts(path)[f"xl/charts/chart{number}.xml"].decode()
    return re.findall(r"<(?:\w+:)?v>([^<]*)</", text)


def test_a_chart_shows_the_new_values_and_the_other_chart_keeps_its_bytes(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _chart(path)
    monkeypatch.setattr(build, "_save", lambda *_, **__: pytest.fail("rebuilt"))
    before = _parts(path)
    _write(path, "C1", 9)
    after = _parts(path)
    assert {name for name in before if before[name] != after[name]} == {SHEET}
    _write(path, "B2", 6)
    assert _points(path, 1) == ["Label", "Other", "2", "6"]
    assert _points(path, 2) == ["Label", "Other", "4", "12"]
    _write(path, "A2", "New name")
    assert _points(path, 1) == ["Label", "New name", "2", "6"]
    _write(path, "B1", "n/a", sheet="Archive")
    _write(path, "B2", None)
    assert _points(path, 1) == ["Label", "New name", "2"]


def _name(path: Path, text: str) -> None:
    named = f'</sheets><definedNames><definedName name="N">{text}</definedName></definedNames>'
    _put(path, ("xl/workbook.xml", "</sheets>(?:<definedNames ?/>)?", named))


def _with_table(path: Path) -> None:
    book = load_workbook(path)
    book["Archive"].append(["Head", "Sum"])
    book["Archive"].append(["x", 1])
    book["Archive"].add_table(Table(displayName="T", ref="A2:B3"))
    book.save(path)


def _with_merge(path: Path) -> None:
    book = load_workbook(path)
    book["Sales"].merge_cells("B1:C1")
    book.save(path)


@pytest.mark.parametrize(
    ("prepare", "sheet", "at", "value"),
    [
        (_with_table, "Archive", "A2", "Header"),
        (lambda path: None, "Sales", "A1", {"v": "Label", "note": "a note"}),
        # The number of sheets is an input that no address shows.
        (lambda path: _put(path, _cell("D1", "<f>SHEETS()</f><v>2</v>")), "Added", "A1", 1),
        (lambda path: _name(path, "SHEETS()"), "Added", "A1", 1),
        # An error until now, and B1 is not one of the cells that the edit writes.
        (lambda path: _put(path, _cell("D1", "<f>added!B1</f><v>0</v>")), "Added", "A1", 1),
        (lambda path: _name(path, "'It''s'!$B$1"), "It's", "A1", 1),
        (
            lambda path: _put(path, **{"xl/charts/chart9.xml": "<c><f>'Q &amp; A'!$B$1</f></c>"}),
            "Q & A",
            "A1",
            1,
        ),
        (
            lambda path: _put(path, ("xl/workbook.xml", "<calcPr ", '<calcPr iterate="1" ')),
            "Sales",
            "B1",
            3,
        ),
        (
            lambda path: _put(
                path, **{"xl/ctrlProps/p.xml": '<formControlPr fmlaLink="Sales!B1"/>'}
            ),
            "Sales",
            "B1",
            3,
        ),
    ],
)
def test_what_a_patch_cannot_settle_goes_to_the_rebuild(
    path: Path, prepare: Callable[[Path], None], sheet: str, at: str, value: Any
) -> None:
    from coscribe.tools.office.xlsx.blocks import parse_blocks
    from coscribe.tools.office.xlsx.engine_openpyxl import write_block
    from coscribe.tools.office.xlsx.patch import CellPatch

    prepare(path)
    blocks = parse_blocks([{"sheet": sheet, "at": at, "rows": [[value]]}])
    workbook = load_workbook(path)
    with pytest.raises(affected.Unsupported):
        patch = CellPatch(path, workbook, blocks, {})
        write_block(workbook, blocks[0])
        patch.bind()


@pytest.mark.parametrize(
    ("formula", "reads"),
    [
        ("B1*2", True),
        ("SUM(A1:C9)", True),
        ("SUM(C1:C9)", False),
        ("SUM(B:B)", True),
        ("SUM(2:9)", False),
        ("SUM('It''s'!B1)", False),
        ("SUM(sales!$B$1)", True),
        ("Archive!B1", False),
        ('IF(A2="B1",1,2)', False),
        # The size of the first range decides how far the second one is read.
        ("SUMIF(C1:C4,1,B0001)", True),
        ('SUMIF(D1:E4,">0",A1)', True),
        # Read only when it is calculated, so it always counts.
        ('INDIRECT("C"&3)', True),
        ("OFFSET(C1,0,-1)", True),
        ("C1:INDEX(A:A,3)", True),
        ("NOW()", True),
        ("Rate*2", True),
        ("Fixed*2", False),
        ("Moving*2", True),
        ("Missing*2", True),
        ("SUM(T[Sum])", True),
        ("SUM(T[Head])", False),
        ("SUM(T)", True),
        ("[1]Sales!B1", False),
        ("Sales:Archive!C9", True),
        ("LET(_xlpm.x,C1,_xlpm.x+1)", False),
        ("#REF!+1", False),
        ("GetRate()", True),
        ("Archive!Local(1)", True),
        ("SUMIF(C1:C2,1,INDEX(A1:B1,1))", True),
        ("SUMIF(C1:D1,1,INDEX(A1:A3,1))", True),
    ],
)
def test_which_formulas_a_cell_reaches(formula: str, reads: bool) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales"
    for name in ("Archive", "It's"):
        book.create_sheet(name)
    sheet.append(["Head", "Sum"])
    sheet.append(["x", 1])
    sheet.add_table(Table(displayName="T", ref="A1:B2"))
    names = {"Rate": "Sales!$B$1", "Fixed": "Sales!$C$1", "Moving": "Sales!C1"}
    names["GetRate"] = "_xlfn.LAMBDA(Sales!$B$1)"
    for name, text in names.items():
        book.defined_names[name] = DefinedName(name, attr_text=text)
    # Loading gives the table its column names.
    book.save(stream := BytesIO())
    book = load_workbook(stream)
    sheet = book["Sales"]
    local = DefinedName("Local", attr_text="_xlfn.LAMBDA(_xlpm.x,Sales!$B$1*_xlpm.x)")
    book["Archive"].defined_names["Local"] = local
    book["Archive"]["A1"] = "=" + formula
    if "!" not in formula and "T[" not in formula:
        sheet["K9"] = "=" + formula
        assert (("Sales", 9, 11) in affected.reached(book, [("Sales", 1, 2)], [])) is reads
        return
    assert (("Archive", 1, 1) in affected.reached(book, [("Sales", 1, 2)], [])) is reads


def test_a_name_inside_a_name_may_belong_to_either_sheet() -> None:
    book = Workbook()
    sales, archive = book.active, book.create_sheet("Archive")
    sales.title = "Sales"
    archive.defined_names["Alias"] = DefinedName("Alias", attr_text="Rate")
    archive.defined_names["Rate"] = DefinedName("Rate", attr_text="Archive!$B$1")
    sales.defined_names["Rate"] = DefinedName("Rate", attr_text="Sales!$C$1")
    sales["D1"], sales["D2"] = "=Archive!Alias", "=Rate"
    assert affected.reached(book, [("Archive", 1, 2)], []) == {("Sales", 1, 4)}
    assert affected.reached(book, [("Sales", 1, 3)], []) == {("Sales", 1, 4), ("Sales", 2, 4)}


def test_an_escaped_sign_in_a_table_heading_does_not_mean_this_row() -> None:
    book = Workbook()
    for row in (["Email@Address", "Sum"], ["x", 1], ["y", 2], ["z", 3]):
        book.active.append(row)
    book.active.add_table(Table(displayName="T", ref="A1:B4"))
    book.save(stream := BytesIO())
    book = load_workbook(stream)
    book.active["D2"] = "=COUNTA(T[[Email'@Address]])"
    book.active["E2"] = "=T[[#This Row],[Sum]]"
    assert affected.reached(book, [("Sheet", 3, 1)], []) == {("Sheet", 2, 4)}
    assert affected.reached(book, [("Sheet", 3, 2)], []) == {("Sheet", 2, 4)}
    assert affected.reached(book, [("Sheet", 2, 2)], []) == {("Sheet", 2, 4), ("Sheet", 2, 5)}


@pytest.mark.parametrize("step", [1, -1], ids=["down", "up"])
def test_a_long_running_total_is_followed_in_either_direction(step: int) -> None:
    book = Workbook()
    rows = range(2, 2000) if step == 1 else range(1998, 0, -1)
    first = 1 if step == 1 else 1999
    book.active.cell(first, 1, 5)
    for row in rows:
        book.active.cell(row, 1, f"=A{row - step}+1")
    assert len(affected.reached(book, [("Sheet", first, 1)], [])) == 1998


STYLES = "xl/styles.xml"


def _call(path: Path, *blocks: dict[str, Any], **more: Any) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    return tools["WriteCells"](path=path.name, blocks=list(blocks), overwrite=True, **more)


@pytest.mark.usefixtures("no_rebuild")
@pytest.mark.parametrize(
    ("block", "changed", "shown"),
    [
        ({"at": "F1", "rows": [["=B1+C1"]]}, {SHEET}, {"F1": 5}),
        ({"at": "B1", "rows": [["=1+4"]]}, {SHEET}, {"B1": 5, "D1": 10, "E1": 13}),
        ({"at": "D1", "rows": [["=B1*3"]]}, {SHEET}, {"D1": 6, "E1": 9}),
        ({"at": "D1", "rows": [[1]]}, {SHEET}, {"D1": 1, "E1": 4}),
        ({"at": "H9", "rows": [["far"]]}, {SHEET}, {"H9": "far"}),
        ({"at": "A3", "rows": [["Third", 4, 1]]}, {SHEET}, {"A3": "Third", "C3": 1, "E2": "high"}),
        ({"at": "G1", "rows": [["=B1"]], "fill_down_to": 2}, {SHEET}, {"G1": 2, "G2": 5}),
        ({"at": "A1", "rows": [["Label"]], "style": {"bold": True}}, {SHEET, STYLES}, {}),
        ({"at": "B3", "rows": [["=B1+B2"]], "like": "B1"}, {SHEET}, {"B3": 7}),
        (
            {"at": "F2", "rows": [["2026-12-23"]]},
            {SHEET, STYLES},
            {"F2": dt.datetime(2026, 12, 23)},
        ),
    ],
    ids=[
        "a formula in a new cell",
        "a formula in place of a value",
        "a formula in place of a formula",
        "a value in place of a formula",
        "a far cell",
        "a new row",
        "a filled column",
        "a look",
        "a copied look",
        "a date",
    ],
)
def test_a_formula_a_look_or_a_new_cell_changes_only_its_parts(
    path: Path, block: dict[str, Any], changed: set[str], shown: dict[str, Any]
) -> None:
    before = _parts(path)
    result = _call(path, {"sheet": "Sales", **block})
    assert result["receipt"]["collateral"] == [] and not result["saved_as_copy"]
    after = _parts(path)
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == changed
    values = load_workbook(path, data_only=True)["Sales"]
    assert {cell: values[cell].value for cell in shown} == shown


@pytest.mark.usefixtures("no_rebuild")
def test_a_new_look_keeps_what_it_does_not_name(path: Path) -> None:
    from openpyxl.styles import Alignment, Font, Protection

    book = load_workbook(path)
    cell = book["Sales"]["B1"]
    cell.font = Font(name="Georgia", size=9, italic=True)
    cell.alignment = Alignment(textRotation=45, horizontal="right")
    cell.protection = Protection(locked=False)
    cell.number_format = "0.0"
    book.save(path)
    _write(path, "A1", "with saved results")
    style = {"bold": True, "num": "#,##0.00", "fill": "FFEE00", "align": "left"}
    _call(path, {"sheet": "Sales", "at": "B1", "rows": [[2]], "style": style})
    cell = load_workbook(path)["Sales"]["B1"]
    assert (cell.font.name, cell.font.sz, cell.font.i, cell.font.b) == ("Georgia", 9, True, True)
    assert (cell.alignment.textRotation, cell.alignment.horizontal) == (45, "left")
    assert not cell.protection.locked
    assert (cell.number_format, cell.fill.fgColor.rgb) == ("#,##0.00", "00FFEE00")
    # The other cells keep the look they had, whose numbers did not move.
    assert load_workbook(path)["Sales"]["B2"].font.name == "Calibri"


@pytest.mark.usefixtures("no_rebuild")
def test_the_same_look_is_added_once(path: Path) -> None:
    look = {"sheet": "Sales", "at": "A1", "rows": [["Label"], ["Other"]], "style": {"bold": True}}
    _call(path, look)
    first = _parts(path)[STYLES]
    _call(path, {"sheet": "Archive", "at": "A1", "rows": [["00127"]], "style": {"bold": True}})
    assert _parts(path)[STYLES] == first


@pytest.mark.usefixtures("no_rebuild")
def test_cells_that_share_a_formula_keep_it_when_its_first_cell_changes(path: Path) -> None:
    _put(
        path,
        _cell("D1", '<f t="shared" ref="D1:D2" si="0">B1*2</f><v>4</v>'),
        _cell("D2", '<f t="shared" si="0"/><v>10</v>'),
    )
    _call(path, {"sheet": "Sales", "at": "D1", "rows": [["=B1*3"]]})
    assert [load_workbook(path)["Sales"][c].value for c in ("D1", "D2")] == ["=B1*3", "=B2*2"]
    values = load_workbook(path, data_only=True)["Sales"]
    assert [values[c].value for c in ("D1", "D2", "E1", "E2")] == [6, 10, 9, "high"]


@pytest.mark.parametrize(
    ("master", "at", "value", "total"),
    [(7, "B2", 25, 65), ("=B1*2", "B3", 55, 60)],
)
def test_splitting_a_shared_sumif_keeps_its_single_start(
    tmp_path: Path, master: int | str, at: str, value: int, total: int
) -> None:
    from xml.etree import ElementTree

    from coscribe.tools.files import build_file_tools

    path = tmp_path / "ledger.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Ledger"
    for flag, amount in zip([1, 1, 0, 1, 1], [10, 20, 30, 40, 50], strict=True):
        sheet.append([flag, amount, None, 0, 0])
    sheet["H1"] = "Ledger note"
    book.create_sheet("Archive").append(["Unrelated"])
    book.save(path)
    _put(
        path,
        _cell("D1", '<f t="shared" ref="D1:D3" si="0">SUMIF(A1:A3,1,B1)</f><v>30</v>'),
        _cell("D2", '<f t="shared" si="0"/><v>60</v>'),
        _cell("D3", '<f t="shared" si="0"/><v>90</v>'),
        _cell("E1", "<f>ZZTESTFAKE(B1)</f><v>10</v>"),
        _cell("E2", "<f>D2*5</f><v>300</v>"),
        _cell("E3", "<f>D3*2</f><v>180</v>"),
    )
    before = _parts(path)
    registry = build_file_tools(tmp_path, office_tools=build_spreadsheet_tools(tmp_path))
    tools = {tool.__name__: tool for tool in registry}
    assert "Ledger note" in tools["Read"](path=path.name, sheet="Ledger")
    result = tools["WriteCells"](
        path=path.name,
        blocks=[
            {"sheet": "Ledger", "at": "D1", "rows": [[master]]},
            {"sheet": "Ledger", "at": at, "rows": [[value]]},
        ],
        overwrite=True,
    )
    assert not result["saved_as_copy"] and not result["receipt"]["collateral"]
    assert result["recalc"]["total_errors"] == 0
    after = _parts(path)
    assert {
        name for name in before.keys() | after.keys() if before.get(name) != after.get(name)
    } == {SHEET}
    xml = ElementTree.fromstring(after[SHEET])
    for address, text in [("D2", "SUMIF(A2:A4,1,B2)"), ("D3", "SUMIF(A3:A5,1,B3)")]:
        formula = xml.find(f".//{{*}}c[@r='{address}']/{{*}}f")
        assert formula is not None and not formula.attrib and formula.text == text
    saved = load_workbook(path)["Ledger"]
    assert saved["D1"].value == master and saved[at].value == value
    values = load_workbook(path, data_only=True)["Ledger"]
    assert [values[c].value for c in ("D2", "D3", "E1", "E2", "E3")] == [
        total,
        90,
        10,
        total * 5,
        180,
    ]


@pytest.fixture
def totals(tmp_path: Path) -> Path:
    path = tmp_path / "totals.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales"
    sheet.append(["Key", "Amount", None, "Total"])
    for key, amount in [(1, 10), (2, 20), (1, 30), (1, 40)]:
        sheet.append([key, amount, None, 0])
    book.save(path)
    return path


def test_replacing_only_the_first_running_total_reaches_the_shared_followers(totals: Path) -> None:
    _put(
        totals,
        _cell("D2", '<f t="shared" ref="D2:D4" si="3">N(D1)+SUMIF(A2,1,B2)</f><v>10</v>'),
        _cell("D3", '<f t="shared" si="3"/><v>10</v>'),
        _cell("D4", '<f t="shared" si="3"/><v>40</v>'),
    )
    result = _write(totals, "D2", 100)
    assert result["receipt"]["requested"] == ["cell Sales!D2"]
    assert not result["receipt"]["collateral"]
    formulas = load_workbook(totals)["Sales"]
    assert formulas["D3"].value == "=N(D2)+SUMIF(A3,1,B3)"
    assert formulas["D4"].value == "=N(D3)+SUMIF(A4,1,B4)"
    values = load_workbook(totals, data_only=True)["Sales"]
    assert [values[c].value for c in ("D2", "D3", "D4")] == [100, 100, 130]


def test_splitting_a_shared_sumif_fills_a_missing_cache_and_keeps_the_formula(totals: Path) -> None:
    _put(
        totals,
        _cell("D2", '<f t="shared" ref="D2:D3" si="3">sumif($A2:$A4, 1, $B2)</f><v>40</v>'),
        _cell("D3", '<f t="shared" si="3"/>'),
    )
    result = _write(totals, "D2", 5)
    assert result["receipt"]["requested"] == ["cell Sales!D2"]
    assert not result["receipt"]["collateral"]
    assert load_workbook(totals)["Sales"]["D3"].value == "=sumif($A3:$A5, 1, $B3)"
    assert load_workbook(totals, data_only=True)["Sales"]["D3"].value == 70


@pytest.mark.usefixtures("no_rebuild")
def test_the_order_of_calculation_forgets_a_formula_that_is_gone(path: Path) -> None:
    chain = "xl/calcChain.xml"
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relation = (
        '<Relationship Id="rId99" Target="calcChain.xml" Type="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships/calcChain"/></Relationships>'
    )
    _put(
        path,
        ("xl/_rels/workbook.xml.rels", "</Relationships>", relation),
        (
            "[Content_Types].xml",
            "</Types>",
            '<Override PartName="/xl/calcChain.xml" ContentType="application/vnd.openxmlformats-'
            'officedocument.spreadsheetml.calcChain+xml"/></Types>',
        ),
        **{
            chain: f'<calcChain xmlns="{main}"><c r="C1" i="2"/><c r="D1" i="1"/><c r="E1"/>'
            '<c r="D2"/><c r="E2"/></calcChain>'
        },
    )
    _call(path, {"sheet": "Sales", "at": "D1", "rows": [[1]]})
    left = re.findall(r'<c r="(\w+)" i="(\d)"', _parts(path)[chain].decode())
    assert left == [("C1", "2"), ("E1", "1"), ("D2", "1"), ("E2", "1")]


@pytest.mark.parametrize(
    ("special", "formula", "shown"),
    [
        # C1 is a subtotal itself, so the new one leaves it out.
        (_cell("C1", "<f>SUBTOTAL(9,B1)</f><v>2</v>"), "=SUBTOTAL(9,B1:C1)", 2),
        (_cell("C1", "<f>B1+1</f><v>3</v>"), "=SUM(B1:C1)", 5),
    ],
    ids=["nested subtotal", "other formulas"],
)
def test_a_total_leaves_out_the_totals_inside_it(
    path: Path, special: tuple[str, str, str], formula: str, shown: int
) -> None:
    _put(path, special)
    _write(path, "F1", formula)
    assert load_workbook(path, data_only=True)["Sales"]["F1"].value == shown


@pytest.mark.parametrize("look", [{"like_row": 1}, {"like": "B1"}])
def test_app_keeps_notes_and_styles_when_assigning_literal_text(look: dict[str, Any]) -> None:
    from coscribe.tools.office.xlsx.blocks import parse_blocks
    from coscribe.tools.office.xlsx.engine_openpyxl import write_block

    workbook = Workbook()
    sheet = workbook.active
    sheet["B1"].number_format = "0.00%"
    value = {"v": "=B1", "text": True, "note": "Example only"}
    (block,) = parse_blocks([{"sheet": sheet.title, "at": "B2", "rows": [[value]], **look}])
    [(saved, styled)] = write_block(workbook, block)
    assert styled and saved is sheet["B2"] and saved.number_format == "0.00%"
    assert saved.data_type == "s" and saved.value == "=B1"
    assert saved.comment.text == "Example only" and saved.comment.author == "coscribe"
    assert sheet["B1"].value is None and sheet["B1"].comment is None


def _saved_patch(path: Path, formula: str) -> None:
    from coscribe.tools.office.xlsx.blocks import parse_blocks
    from coscribe.tools.office.xlsx.engine_openpyxl import write_block
    from coscribe.tools.office.xlsx.patch import CellPatch

    workbook = load_workbook(path)
    blocks = parse_blocks([{"sheet": "Sales", "at": "F1", "rows": [[formula]]}])
    patch = CellPatch(path, workbook, blocks, {})
    write_block(workbook, blocks[0])
    patch.bind()
    patch.save(path.with_name("out.xlsx"))


@pytest.mark.parametrize("formula", ["=ISFORMULA(D1)", "=FORMULATEXT(D1)"])
def test_a_formula_about_a_formula_is_not_worked_out_from_values(path: Path, formula: str) -> None:
    with pytest.raises(affected.Unsupported, match="reads another formula"):
        _saved_patch(path, formula)


@pytest.mark.parametrize("local", [False, True])
def test_a_name_that_stands_for_a_total_goes_to_the_rebuild(path: Path, local: bool) -> None:
    from openpyxl.workbook.defined_name import DefinedName

    book = load_workbook(path)
    names = book["Sales"].defined_names if local else book.defined_names
    names["Total"] = DefinedName("Total", attr_text="SUBTOTAL(9,Sales!$B$1:$C$1)")
    book.save(path)
    with pytest.raises(affected.Unsupported, match="stands for a total"):
        _saved_patch(path, "=Total")


def _with_what_a_rebuild_loses(path: Path) -> None:
    title = "<is><r><t>Sales </t></r><r><rPr><b/></rPr><t>2025</t></r></is>"
    _put(
        path,
        _cell("A1", title, "inlineStr"),
        (
            SHEET,
            "</worksheet>",
            '<headerFooter differentOddEven="1"><oddHeader>&amp;L&amp;"Arial,Bold"Office'
            "</oddHeader><evenHeader>Even</evenHeader></headerFooter></worksheet>",
        ),
        (
            "xl/workbook.xml",
            'name="Archive"([^>]*)state="visible"',
            'name="Archive" sheetId="2" state="hidden"',
        ),
        (
            "xl/workbook.xml",
            "</sheets>(?:<definedNames ?/>)?",
            '</sheets><definedNames><definedName name="Rate">Sales!$B$2</definedName>'
            "</definedNames>",
        ),
        (
            "_rels/.rels",
            "</Relationships>",
            '<Relationship Id="own" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/customXml" Target="customXml/item1.xml"/></Relationships>',
        ),
        **{"customXml/item1.xml": "<own>kept</own>"},
    )


@pytest.mark.usefixtures("no_rebuild")
def test_a_new_sheet_leaves_the_parts_of_the_others_as_they_are(path: Path) -> None:
    _with_what_a_rebuild_loses(path)
    before = _parts(path)
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    rows = [
        ["Item", {"v": "Value", "s": {"bold": True}}],
        ["From a sheet", {"f": "=Sales!D1*2", "s": {"num": "0.0"}}],
        ["From a name", "=Rate+1"],
        ["From a hidden sheet, with a long label", "=Archive!C1"],
    ]
    report = tools["WriteCells"](
        path=path.name, blocks=[{"sheet": "Q & A", "at": "A1", "rows": rows}]
    )
    after = _parts(path)

    assert report["saved_as_copy"] is False and report["lost_if_saved_over_original"] == []
    assert "sheet Q & A" in report["receipt"]["requested"]
    assert report["receipt"]["collateral"] == []
    changed = {name for name in before if before[name] != after[name]}
    assert changed == {
        "xl/workbook.xml",
        "xl/_rels/workbook.xml.rels",
        "[Content_Types].xml",
        "xl/styles.xml",
    }
    assert after.keys() - before.keys() == {"xl/worksheets/sheet3.xml"}
    book, values = load_workbook(path), load_workbook(path, data_only=True)
    assert book.sheetnames == ["Sales", "Archive", "Q & A"]
    assert [sheet.sheet_state for sheet in book] == ["visible", "hidden", "visible"]
    new = book["Q & A"]
    assert [cell.value for cell in values["Q & A"]["B"]] == ["Value", 8, 6, 14]
    assert (new["B1"].font.b, new["B2"].number_format) == (True, "0.0")
    assert new.column_dimensions["A"].width > 30


@pytest.mark.usefixtures("no_rebuild")
def test_a_new_sheet_and_edits_of_an_old_one_in_one_call(path: Path) -> None:
    _put(
        path,
        (
            "[Content_Types].xml",
            "</Types>",
            '<Override PartName="/xl/calcChain.xml" ContentType="application/vnd.openxmlformats-'
            'officedocument.spreadsheetml.calcChain+xml"/></Types>',
        ),
        (
            "xl/_rels/workbook.xml.rels",
            "</Relationships>",
            '<Relationship Id="chain" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/calcChain" Target="calcChain.xml"/></Relationships>',
        ),
        **{
            "xl/calcChain.xml": '<calcChain xmlns="http://schemas.openxmlformats.org/spreadsheetml'
            '/2006/main"><c r="D1" i="1"/><c r="E1"/><c r="D2"/><c r="E2"/><c r="C1" i="2"/>'
            "</calcChain>"
        },
    )
    chain = _parts(path)["xl/calcChain.xml"]
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    blocks = [
        {"sheet": "Totals", "at": "A1", "rows": [["=Sales!E1", "=Notes!A1*2"]]},
        {"sheet": "Sales", "at": "B1", "rows": [[10]]},
        {"sheet": "Notes", "at": "A1", "rows": [[21]]},
    ]
    tools["WriteCells"](path=path.name, blocks=blocks, overwrite=True)

    values = load_workbook(path, data_only=True)
    assert values.sheetnames == ["Sales", "Archive", "Totals", "Notes"]
    assert [cell.value for cell in values["Totals"][1]] == [23, 42]
    assert [cell.value for cell in values["Sales"][1]] == ["Label", 10, 3, 20, 23]
    # Excel adds the formulas that its list does not have yet.
    assert _parts(path)["xl/calcChain.xml"] == chain


@pytest.mark.usefixtures("no_rebuild")
def test_a_new_sheet_takes_numbers_that_are_free(path: Path) -> None:
    _put(
        path,
        ("xl/workbook.xml", 'sheetId="1"', 'sheetId="9"'),
        **{"xl/worksheets/Sheet3.xml": "<unused/>"},
    )
    _write(path, "A1", "x", "New")
    parts = _parts(path)
    assert "xl/worksheets/sheet4.xml" in parts
    book = parts["xl/workbook.xml"].decode()
    assert re.search(r'name="New" sheetId="10"', book)
    ids = re.findall(r'Id="([^"]+)"', parts["xl/_rels/workbook.xml.rels"].decode())
    assert len(ids) == len(set(ids))


def test_index_endpoint_includes_the_gap_and_all_selector_dependencies() -> None:
    book = Workbook()
    sheet = book.active
    book.create_sheet("Inputs")
    sheet["F3"] = "=Inputs!A1+1"
    sheet["D1"] = "=SUM($C$4:INDEX($A$6:$B$8,F3,G3))"
    sheet["D2"] = "=D1*3"
    total = {("Sheet", 1, 4), ("Sheet", 2, 4)}
    for row, column in [(4, 3), (4, 1), (5, 2), (8, 3), (8, 1), (3, 6), (3, 7)]:
        assert affected.reached(book, [("Sheet", row, column)], []) == total
    assert affected.reached(book, [("Inputs", 1, 1)], []) == total | {("Sheet", 3, 6)}
    assert affected.reached(book, [], [("Sheet", 1, 4)]) == total
    assert not affected.reached(book, [("Sheet", 3, 8), ("Sheet", 9, 1)], [])


@pytest.mark.parametrize(
    "formula",
    [
        'SUM(A1:INDEX(A1:A9,INDIRECT("F3")))',
        "SUM(A1:INDEX(A1:A9,RANDBETWEEN(1,9)))",
        "SUM(A1:INDEX(Missing,3))",
        "SUM(A1:INDEX(Archive!A1:A9,3))",
        "SUM(A1:INDEX(A1:A9,3):D9)",
        "SUM(A1:INDEX((A1:A9,B1:B9),3))",
    ],
)
def test_uncertain_index_inputs_still_count_as_affected(formula: str) -> None:
    book = Workbook()
    book.create_sheet("Archive")
    book.active["D1"] = "=" + formula
    assert affected.reached(book, [("Sheet", 3, 8)], []) == {("Sheet", 1, 4)}


@pytest.mark.usefixtures("no_rebuild")
def test_a_kept_index_sum_still_feeds_real_results_and_errors(path: Path) -> None:
    _put(
        path,
        _cell("D1", "<f>SUM(B1:INDEX(B1:B2,1))</f><v>2</v>"),
        _cell("E1", "<f>D1+C1</f><v>5</v>"),
        _cell("D2", "<f>SUM(B1:INDEX(B1:B2,1))=2</f><v>1</v>", "b"),
        _cell("E2", '<f>IF(D2,"yes","no")</f><v>yes</v>', "str"),
    )
    assert _write(path, "C1", 8)["receipt"]["allowed_consequences"] == ["recalculated Sales!E1"]
    assert load_workbook(path, data_only=True)["Sales"]["E1"].value == 10
    result = _write(path, "C1", "text")
    assert result["receipt"]["new_errors"] == ["Sales!E1 #VALUE!"]
    assert result["recalc"]["error_locations"] == {"#VALUE!": ["Sales!E1"]}
    sheet = load_workbook(path, data_only=True)["Sales"]
    assert sheet["D1"].value == 2 and sheet["E1"].value == "#VALUE!"
    assert sheet["D2"].value is True and sheet["E2"].value == "yes"


@pytest.mark.parametrize("named", [False, True])
def test_iferror_cannot_prove_an_index_result_even_when_the_number_matches(
    path: Path, named: bool
) -> None:
    if named:
        _name(path, "Sales!$B$1:INDEX(Sales!$B$1:$B$2,1)")
    source = "N" if named else "B1:INDEX(B1:B2,1)"
    _put(path, _cell("D1", f"<f>IFERROR(SUM({source}),2)</f><v>2</v>"))
    original = path.read_bytes()
    with pytest.raises(ValueError, match="unverified at Sales!D1"):
        _write(path, "B1", 8)
    assert path.read_bytes() == original


def test_an_index_example_in_text_does_not_block_a_real_edit(path: Path) -> None:
    result = _write(path, "D2", '=B2&"A1:INDEX(B1:B2,1)"')
    assert result["recalc"]["status"] == "success"
    assert load_workbook(path, data_only=True)["Sales"]["D2"].value == "5A1:INDEX(B1:B2,1)"


@pytest.mark.parametrize(
    ("formula", "calculation"),
    [
        ('SUMIF(A1:A3,"OPEN",B1)', 'SUMIF(A1:A3,"OPEN",B1:B3)'),
        ('SUMIF(A1:A3,"OPEN",B1:B2)', 'SUMIF(A1:A3,"OPEN",B1:B3)'),
        ('SUMIF(A1:A3,"OPEN",B1:B3)', 'SUMIF(A1:A3,"OPEN",B1:B3)'),
        ("SUMIF(A1,1,B1)", "SUMIF(A1:A1,1,B1:B1)"),
        ("SUMIF(A1:B3,IF(C1,1,2),'New York'!$D$5)", "SUMIF(A1:B3,IF(C1,1,2),'New York'!D5:E7)"),
        ('SUMIF(A1:A3,"a,b",(B1))', 'SUMIF(A1:A3,"a,b",(B1:B3))'),
        ('"SUMIF(A1:A3,1,B1)"', '"SUMIF(A1:A3,1,B1)"'),
        ("SUMIF(A1:A3,1)", "SUMIF(A1:A3,1)"),
        ("SUMIF(A1:A3,1,B1048576)", None),
        ("SUMIF(A1:B1,1,XFD1)", None),
        ("SUMIF(A:A,1,B1)", None),
        ("SUMIF(Unknown,1,B1)", None),
        ("SUMIF(A1:A3,1,INDEX(B1:B3,1))", None),
        ("SUMIF(A1:A3,1,B1)+SUM(A1:INDEX(A1:A3,2))", None),
    ],
)
def test_sumif_expands_only_the_calculation_copy(formula: str, calculation: str | None) -> None:
    book = Workbook()
    book.create_sheet("New York")
    references = affected.References(book)
    assert references.calculation_text(formula, ("Sheet", 1, 4)) == calculation


def test_a_name_cannot_hide_a_short_sumif_from_verification() -> None:
    book = Workbook()
    book.defined_names["Total"] = DefinedName("Total", attr_text="SUMIF(Sheet!A1:A3,1,Sheet!B1)")
    assert affected.References(book).calculation_text("Total+1", ("Sheet", 1, 4)) is None
