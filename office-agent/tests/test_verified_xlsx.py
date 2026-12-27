"""Field-level receipts and refusal through the public Excel tools (#1549)."""

from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font

from coscribe.tools.office.xlsx import build_spreadsheet_tools


def _book(root: Path) -> tuple[Path, dict[str, Any]]:
    path = root / "budget.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Inputs"
    sheet.append(["Item", "Cost"])
    sheet.append(["Food", 100])
    sheet.append(["Travel", 30])
    summary = book.create_sheet("Summary")
    summary.append(["Item", "Total"])
    summary.append(["Food", "=Inputs!B2*2"])
    summary.append(["All", "=B2+Inputs!B3"])
    archive = book.create_sheet("Archive")
    archive.append(["Keep", 9])
    archive["A1"].font = sheet["A1"].font = Font(bold=True)
    archive.conditional_formatting.add("B1", CellIsRule(operator="greaterThan", formula=["3"]))
    book.save(path)
    return path, {tool.__name__: tool for tool in build_spreadsheet_tools(root)}


def _write(tools: dict[str, Any]) -> dict[str, Any]:
    return tools["WriteCells"](
        path="budget.xlsx",
        blocks=[{"sheet": "Inputs", "at": "B2", "rows": [[125], [30]]}],
        overwrite=True,
    )


def test_public_comparison_matches_the_writer_for_checked_results(tmp_path: Path) -> None:
    from coscribe_xlsx import Scope, snapshot

    path, tools = _book(tmp_path)
    scope = Scope(snapshot(path), requested={("Inputs", "cell", "B2")})
    scope.allowed.add(("Inputs", "width", "B"))
    receipt = _write(tools)["receipt"]
    after = snapshot(path)
    report = scope.differences(after, verified_caches=True)
    assert receipt == {
        "requested": report.requested,
        "allowed_consequences": report.allowed_consequences,
        "collateral": report.collateral,
    }
    assert not report.unverified
    # Reading a pair alone cannot attest to the writer's calculated numbers.
    assert scope.differences(after).unverified == {
        ("Summary", "recalculated", address): "unchecked_cache" for address in ("B2", "B3")
    }


def test_multi_area_conditional_rule_uses_the_saved_range_in_the_receipt(tmp_path: Path) -> None:
    path, tools = _book(tmp_path)
    rule = {"op": "conditional", "sheet": "Inputs", "range": "D2:D10 B2:B10", "rule": "data_bar"}
    receipt = tools["EditSpreadsheet"](path=path.name, ops=[rule])["receipt"]
    assert receipt["requested"] == ["rule Inputs!B2:B10 D2:D10 #1"]
    (saved,) = load_workbook(path)["Inputs"].conditional_formatting
    assert str(saved.sqref) == "B2:B10 D2:D10"


def test_receipt_counts_only_actual_changes_and_separates_caches(tmp_path: Path) -> None:
    path, tools = _book(tmp_path)
    edit = tools["EditSpreadsheet"]
    rule = {"op": "conditional", "sheet": "Inputs", "range": "B2:B3", "rule": "data_bar"}
    receipt = edit(path=path.name, ops=[rule])["receipt"]
    assert receipt["requested"] == ["rule Inputs!B2:B3 #1"]
    assert receipt["allowed_consequences"] == ["recalculated Summary!B2", "recalculated Summary!B3"]
    chart = {"op": "chart", "sheet": "Summary", "kind": "column", "source": "A1:B3", "at": "E2"}
    receipt = edit(path=path.name, ops=[chart])["receipt"]
    assert receipt["requested"] == ["chart Summary!E2", "series Summary!E2 #1"]
    assert receipt["allowed_consequences"] == ["chart cache Summary!E2 #1"]

    receipt = _write(tools)["receipt"]
    assert receipt["requested"] == ["cell Inputs!B2"]
    assert receipt["allowed_consequences"] == [
        "chart cache Summary!E2 #1",
        "recalculated Summary!B2",
        "recalculated Summary!B3",
    ]
    assert receipt["collateral"] == []
    saved = load_workbook(path)
    assert saved["Summary"]["B2"].value == "=Inputs!B2*2"
    assert saved["Archive"]["B1"].value == 9
    assert len(saved["Inputs"].conditional_formatting) == 1
    assert load_workbook(path, data_only=True)["Summary"]["B3"].value == 280
    with ZipFile(path) as archive:
        from xml.etree import ElementTree

        xml = ElementTree.fromstring(archive.read("xl/charts/chart1.xml"))
        points = xml.findall(".//{*}val/{*}numRef/{*}numCache/{*}pt/{*}v")
        assert [float(v.text) for v in points] == [250, 280]
    assert _write(tools)["receipt"]["requested"] == []


@pytest.mark.parametrize(
    "change,detail",
    [
        ("width", "width Inputs!D"),
        ("cell", "cell Archive!B1"),
        ("style", "style Archive!A1"),
        ("rule", "rule Archive!B1"),
    ],
)
@pytest.mark.usefixtures("workbook_rebuild")
def test_extra_change_in_staged_workbook_refuses_the_whole_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str, detail: str
) -> None:
    from coscribe.tools.office.xlsx import build

    path, tools = _book(tmp_path)
    previous = path.read_bytes()
    save = build._save

    def corrupt(book: Any, target: Path) -> Path:
        stage = save(book, target)
        staged = load_workbook(stage)
        if change == "width":
            staged["Inputs"].column_dimensions["D"].width = 32
        elif change == "cell":
            staged["Archive"]["B1"] = 10
        elif change == "style":
            staged._fonts[staged["Inputs"]["A1"]._style.fontId].bold = False
        else:
            staged["Archive"].conditional_formatting["B1"][0].formula = ["30"]
        staged.save(stage)
        return stage

    with monkeypatch.context() as patch:
        patch.setattr(build, "_save", corrupt)
        with pytest.raises(ValueError, match="collateral") as refused:
            _write(tools)
    assert detail in str(refused.value)
    assert path.read_bytes() == previous
    assert list(tmp_path.iterdir()) == [path]
    assert _write(tools)["receipt"]["requested"] == ["cell Inputs!B2"]
    assert load_workbook(path)["Inputs"]["B2"].value == 125


def test_unknown_value_does_not_replace_the_original(tmp_path: Path) -> None:
    path, tools = _book(tmp_path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="unverified.*Inputs!C2"):
        tools["WriteCells"](
            path=path.name,
            blocks=[{"sheet": "Inputs", "at": "C2", "rows": [['=CUBEVALUE("x")']]}],
        )
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_hiding_a_column_keeps_its_inherited_width(tmp_path: Path) -> None:
    from coscribe_xlsx.columns import explicit_width_starts

    path, tools = _book(tmp_path)
    hide = {"op": "cols", "sheet": "Inputs", "cols": "B", "hidden": True}
    receipt = tools["EditSpreadsheet"](path=path.name, ops=[hide])["receipt"]
    assert receipt["requested"] == ["column Inputs!B"]
    assert load_workbook(path)["Inputs"].column_dimensions["B"].hidden
    assert 2 not in explicit_width_starts(path, "Inputs")


def test_prefixed_chart_xml_keeps_its_series_on_a_cell_edit(tmp_path: Path) -> None:
    from xml.etree import ElementTree

    path, tools = _book(tmp_path)
    chart = {"op": "chart", "sheet": "Summary", "kind": "column", "source": "A1:B3", "at": "E2"}
    tools["EditSpreadsheet"](path=path.name, ops=[chart])
    part = "xl/charts/chart1.xml"
    with ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    root = ElementTree.fromstring(parts[part])
    ElementTree.indent(root)
    parts[part] = ElementTree.tostring(root, encoding="utf-8")
    with ZipFile(path, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)

    receipt = _write(tools)["receipt"]
    assert receipt["requested"] == ["cell Inputs!B2"]
    assert "chart cache Summary!E2 #1" in receipt["allowed_consequences"]
    assert len(load_workbook(path)["Summary"]._charts[0].series) == 1


def test_batch_targets_follow_a_sheet_rename(tmp_path: Path) -> None:
    path, tools = _book(tmp_path)
    ops = [
        {"op": "cols", "sheet": "Archive", "cols": "B", "width": 24},
        {"op": "rename_sheet", "sheet": "Archive", "name": "Data"},
    ]
    receipt = tools["EditSpreadsheet"](path=path.name, ops=ops)["receipt"]
    assert receipt["requested"] == ["sheet Archive", "sheet Data", "width Data!B"]
    assert load_workbook(path)["Data"].column_dimensions["B"].width == 24


@pytest.mark.usefixtures("workbook_rebuild")
def test_border_on_existing_merge_only_allows_the_written_edge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openpyxl.styles import Border, Side

    from coscribe.tools.office.xlsx import build

    path, tools = _book(tmp_path)
    book = load_workbook(path)
    sheet = book.create_sheet("Title")
    sheet["A1"] = "Report"
    sheet.merge_cells("A1:B2")
    book.save(path)
    block = {
        "sheet": "Title",
        "at": "A1",
        "rows": [["Report"]],
        "style": {"border": {"bottom": "thin"}},
    }
    original = path.read_bytes()
    save = build._save

    def add_unrequested_top_border(workbook: Any, target: Path) -> Path:
        anchor = workbook["Title"]["A1"]
        anchor.border = anchor.border + Border(top=Side(style="thick"))
        return save(workbook, target)

    with monkeypatch.context() as patch:
        patch.setattr(build, "_save", add_unrequested_top_border)
        with pytest.raises(ValueError, match="collateral.*style Title!B1"):
            tools["WriteCells"](path=path.name, blocks=[block], overwrite=True)
    assert path.read_bytes() == original

    receipt = tools["WriteCells"](path=path.name, blocks=[block], overwrite=True)["receipt"]
    assert receipt["requested"] == ["style Title!A1"]
    styles = [s for s in receipt["allowed_consequences"] if s.startswith("style ")]
    assert styles == ["style Title!A2", "style Title!B2"]
    saved = load_workbook(path)["Title"]
    assert "A1:B2" in saved.merged_cells
    assert saved["A2"].border.bottom.style == saved["B2"].border.bottom.style == "thin"


def test_merge_reports_new_edge_borders_as_consequences(tmp_path: Path) -> None:
    from openpyxl.styles import Border, Side

    path, tools = _book(tmp_path)
    book = load_workbook(path)
    line = Side(style="thin")
    book["Inputs"]["D1"].border = Border(top=line, bottom=line, left=line, right=line)
    book.save(path)
    op = {"op": "merge", "sheet": "Inputs", "range": "D1:E2"}
    receipt = tools["EditSpreadsheet"](path=path.name, ops=[op])["receipt"]
    assert receipt["requested"] == ["merge Inputs!D1:E2"]
    styles = [s for s in receipt["allowed_consequences"] if s.startswith("style ")]
    assert styles == ["style Inputs!D2", "style Inputs!E1", "style Inputs!E2"]
    assert load_workbook(path)["Inputs"]["E2"].border.bottom.style == "thin"


@pytest.mark.parametrize("gap", ['""', '"Pending"', "NA()", "Inputs!B2>0"])
def test_verified_chart_gap_omits_the_point_and_keeps_the_index(tmp_path: Path, gap: str) -> None:
    from xml.etree import ElementTree as ET

    path, tools = _book(tmp_path)
    book = load_workbook(path)
    book["Summary"]["B2"] = f"=IF(Inputs!B2>0,{gap},1)"
    book["Summary"]["B3"] = "=Inputs!B3*2"
    book.save(path)
    chart = {"op": "chart", "sheet": "Summary", "kind": "column", "source": "A1:B3", "at": "E2"}
    tools["EditSpreadsheet"](path=path.name, ops=[chart])
    tools["RecalculateSpreadsheet"](path=path.name)
    with ZipFile(path) as archive:
        xml = ET.fromstring(archive.read("xl/charts/chart1.xml"))
    cache = xml.find(".//{*}val/{*}numRef/{*}numCache")
    assert cache.find("{*}ptCount").get("val") == "2"
    (point,) = cache.findall("{*}pt")
    assert point.get("idx") == "1" and float(point.findtext("{*}v")) == 60


def test_literal_text_in_a_formula_series_leaves_a_gap_on_an_unrelated_edit(tmp_path: Path) -> None:
    from openpyxl.chart import BarChart, Reference

    path, tools = _book(tmp_path)
    book = load_workbook(path)
    sheet = book["Summary"]
    sheet["B2"] = "=Inputs!B3*2"
    sheet["B3"] = "Pending"
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=2, max_row=3))
    sheet.add_chart(chart, "E2")
    book.save(path)

    receipt = _write(tools)["receipt"]
    assert receipt["requested"] == ["cell Inputs!B2"]
    assert "chart cache Summary!E2 #1" in receipt["allowed_consequences"]
    saved = load_workbook(path)["Summary"]
    assert saved["B3"].value == "Pending"
    cache = saved._charts[0].series[0].val.numRef.numCache
    assert cache.ptCount == 2
    assert [(point.idx, point.v) for point in cache.pt] == [(0, 60)]


@pytest.mark.usefixtures("workbook_rebuild")
def test_imported_literal_series_rebuilds_the_cache_with_a_gap(tmp_path: Path) -> None:
    from openpyxl.chart import BarChart, Reference
    from openpyxl.chart.data_source import NumData, NumVal

    path, tools = _book(tmp_path)
    book = load_workbook(path)
    sheet = book["Summary"]
    sheet["B2"], sheet["B3"] = "Pending", 100
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=2, max_row=3))
    chart.series[0].val.numRef.numCache = NumData(ptCount=2, pt=[NumVal(idx=1, v=90)])
    sheet.add_chart(chart, "E2")
    book.save(path)

    receipt = _write(tools)["receipt"]
    assert receipt == {
        "requested": ["cell Inputs!B2"],
        "allowed_consequences": ["chart cache Summary!E2 #1"],
        "collateral": [],
    }
    saved = load_workbook(path)["Summary"]
    assert saved["B2"].value == "Pending"
    cache = saved._charts[0].series[0].val.numRef.numCache
    assert cache.ptCount == 2
    assert [(point.idx, point.v) for point in cache.pt] == [(1, 100)]


def test_imported_text_categories_keep_their_range_when_cached(tmp_path: Path) -> None:
    from openpyxl.chart import BarChart, Reference

    path, tools = _book(tmp_path)
    book = load_workbook(path)
    sheet = book["Inputs"]
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=2, max_row=3))
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=3))
    ref = chart.series[0].cat.numRef.f
    sheet.add_chart(chart, "E2")
    book.save(path)
    receipt = _write(tools)["receipt"]
    assert receipt["requested"] == ["cell Inputs!B2"]
    assert "chart cache Inputs!E2 #1" in receipt["allowed_consequences"]
    saved = load_workbook(path)["Inputs"]._charts[0].series[0].cat.strRef
    assert saved.f == ref and [p.v for p in saved.strCache.pt] == ["Food", "Travel"]


def test_rename_preserves_print_ranges_under_the_new_name(tmp_path: Path) -> None:
    path, tools = _book(tmp_path)
    book = load_workbook(path)
    book["Archive"].print_area = ["A1:B3", "D2:E3"]
    book.save(path)
    op = {"op": "rename_sheet", "sheet": "Archive", "name": "New data"}
    receipt = tools["EditSpreadsheet"](path=path.name, ops=[op])["receipt"]
    assert receipt["requested"] == ["sheet Archive", "sheet New data"]
    assert load_workbook(path)["New data"].print_area == "'New data'!$A$1:$B$3,'New data'!$D$2:$E$3"


def test_chart_caches_a_calculated_date_as_a_serial_number(tmp_path: Path) -> None:
    from datetime import datetime
    from xml.etree import ElementTree as ET

    from openpyxl.utils.datetime import to_excel

    path, tools = _book(tmp_path)
    book = load_workbook(path)
    cell = book["Summary"]["B2"]
    cell.value = "=DATE(2026,12,17)"
    cell.number_format = "yyyy-mm-dd"
    book["Summary"]["B3"] = "=B2+1"
    book.save(path)
    chart = {"op": "chart", "sheet": "Summary", "kind": "column", "source": "A1:B3", "at": "E2"}
    tools["EditSpreadsheet"](path=path.name, ops=[chart])
    tools["RecalculateSpreadsheet"](path=path.name)
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("xl/charts/chart1.xml"))
    point = root.findtext(".//{*}val/{*}numRef/{*}numCache/{*}pt/{*}v")
    assert float(point) == to_excel(datetime(2026, 12, 17), book.epoch)


def test_writer_refuses_rebound_local_rate_even_when_the_global_name_is_unchanged(tmp_path: Path):
    from coscribe_xlsx import snapshot
    from xlsxwriter import Workbook as CachedBook

    from coscribe.tools.office.xlsx.guard import WorkbookEdit

    original = tmp_path / "sales.xlsx"
    candidate = tmp_path / "candidate.xlsx"
    for path, value, row, result in ((original, 7, 2, 14), (candidate, 8, 3, 24)):
        with CachedBook(path) as book:
            sales = book.add_worksheet("Sales")
            sales.write_column("F2", [2, 3, 5])
            book.define_name("Rate", "=Sales!$F$4")
            book.define_name("Sales!Rate", f"=Sales!$F${row}")
            sales.write("B2", value)
            sales.write_formula("C2", "=B2*Rate", None, result)

    source = original.read_bytes()
    edit = WorkbookEdit(original, "WriteCells")
    edit.scope.before = snapshot(original)
    edit.scope.requested.add(("Sales", "cell", "B2"))
    with pytest.raises(ValueError, match="name Sales!Rate"):
        edit.verify(candidate, load_workbook(candidate), {"status": "ok"})
    assert original.read_bytes() == source


def test_delete_preceding_sheet_keeps_local_name_binding(tmp_path: Path) -> None:
    from openpyxl.workbook.defined_name import DefinedName

    path = tmp_path / "sales.xlsx"
    book = Workbook()
    book.active.title = "Unused"
    sales = book.create_sheet("Sales")
    sales["F2"] = 2
    sales.defined_names.add(DefinedName("Rate", attr_text="Sales!$F$2"))
    book.save(path)
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(tmp_path)}
    result = tools["EditSpreadsheet"](
        path=path.name, ops=[{"op": "delete_sheet", "sheet": "Unused"}]
    )
    assert result["receipt"]["collateral"] == []
    saved = load_workbook(path)
    assert saved.sheetnames == ["Sales"]
    assert saved["Sales"].defined_names["Rate"].attr_text == "Sales!$F$2"


def _ledger(path: Path, total: str = "=SUM(B4:INDEX(B4:B8,F3))") -> dict[str, Any]:
    from xlsxwriter import Workbook as CachedBook

    with CachedBook(path) as book:
        sheet = book.add_worksheet("Ledger")
        money = book.add_format({"num_format": "#,##0.00"})
        sheet.write_row("A3", ["Synthetic item", "Amount"])
        sheet.write_column("A4", [f"Item {i}" for i in range(4, 9)])
        sheet.write_column("B4", [12, 16, 25, 39, 48], money)
        sheet.write("F3", 3)
        sheet.write("H3", "Old synthetic label")
        sheet.set_column("D:D", 18)
        sheet.set_column("H:H", 28)
        sheet.write_formula("D1", total, money, 53)
        sheet.write_formula("D2", "=D1*3", money, 159)
        sheet.write_formula("G1", "=2+3", money, 5)
        other = book.add_worksheet("Reference")
        other.hide()
        other.write_row("A1", ["Synthetic unaffected neighbor", 9])
        other.write_formula("C1", "=B1*2", None, 18)
    return _read_ledger(path)


def _read_ledger(path: Path) -> dict[str, Any]:
    from coscribe.tools.files import build_file_tools

    registry = build_file_tools(path.parent, office_tools=build_spreadsheet_tools(path.parent))
    tools = {tool.__name__: tool for tool in registry}
    assert "Old synthetic label" in tools["Read"](path=path.name, sheet="Ledger")
    return tools


def _update(tools: dict[str, Any], path: Path, at: str, value: Any) -> dict[str, Any]:
    return tools["WriteCells"](
        path=path.name,
        blocks=[{"sheet": "Ledger", "at": at, "rows": [[value]]}],
        overwrite=True,
    )


@pytest.mark.parametrize("total", ["=SUM(B4:INDEX(B4:B8,F3))", "=SUM(B4:B6)"])
def test_label_edit_keeps_native_total_and_dependent_through_public_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, total: str
) -> None:
    from xml.etree import ElementTree

    from coscribe.tools.office.xlsx.guard import WorkbookEdit

    path = tmp_path / "ledger.xlsx"
    tools = _ledger(path, total)
    with ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    staged = []
    verify = WorkbookEdit.verify

    def observe(edit: WorkbookEdit, candidate: Path, *args: Any, **kwargs: Any) -> None:
        verify(edit, candidate, *args, **kwargs)
        staged.append(candidate.read_bytes())

    monkeypatch.setattr(WorkbookEdit, "verify", observe)
    result = _update(tools, path, "H3", "New synthetic label")
    assert staged == [path.read_bytes()]
    assert not result["saved_as_copy"]
    assert result["receipt"] == {
        "requested": ["cell Ledger!H3"],
        "allowed_consequences": [],
        "collateral": [],
    }
    assert result["recalc"]["total_errors"] == 0
    assert "unchanged" not in result["recalc"]
    sheet = "xl/worksheets/sheet1.xml"
    with ZipFile(path) as saved:
        assert saved.namelist() == list(parts)
        assert {name for name in parts if saved.read(name) != parts[name]} == {sheet}
        root = ElementTree.fromstring(saved.read(sheet))
        for address, formula, value in [("D1", total[1:], "53"), ("D2", "D1*3", "159")]:
            node = root.find(f".//{{*}}c[@r='{address}']")
            assert node is not None and node.get("t", "n") == "n"
            assert (node.findtext("{*}f"), node.findtext("{*}v")) == (formula, value)
    formulas = load_workbook(path)["Ledger"]
    assert [formulas[a].value for a in ("D1", "D2", "H3")] == [
        total,
        "=D1*3",
        "New synthetic label",
    ]
    assert formulas["D1"].number_format == "#,##0.00"
    values = load_workbook(path, data_only=True)
    assert [values["Ledger"][a].value for a in ("D1", "D2", "G1")] == [53, 159, 5]
    assert values["Reference"].sheet_state == "hidden" and values["Reference"]["C1"].value == 18


def test_label_edit_still_lists_the_original_add_in_cache(tmp_path: Path) -> None:
    from xlsxwriter import Workbook as CachedBook

    path = tmp_path / "custom.xlsx"
    with CachedBook(path) as book:
        sheet = book.add_worksheet("Ledger")
        sheet.write("A1", 2)
        sheet.write_formula("B1", "=ZZTESTFAKE(A1)", None, 2)
        sheet.write("C1", "Old synthetic label")
    result = _update(_read_ledger(path), path, "C1", "New synthetic label")
    assert result["recalc"]["unchanged"] == ["Ledger!B1"]
    assert result["recalc"]["total_errors"] == 0
    assert load_workbook(path)["Ledger"]["B1"].value == "=ZZTESTFAKE(A1)"
    assert load_workbook(path, data_only=True)["Ledger"]["B1"].value == 2


@pytest.mark.parametrize(
    ("at", "value"),
    [
        ("B5", 27),
        ("F3", 2),
        ("H3", {"v": "Revised", "note": "Needs the rebuild"}),
        ("recalculate", None),
    ],
)
def test_unverified_index_endpoint_cannot_replace_a_file_or_copy(
    tmp_path: Path, at: str, value: Any
) -> None:
    path = tmp_path / "ledger.xlsx"
    tools = _ledger(path)
    (tmp_path / "ledger (coscribe).xlsx").write_bytes(path.read_bytes())
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="unverified at Ledger!D1"):
        if at == "recalculate":
            tools["RecalculateSpreadsheet"](path=path.name)
        else:
            _update(tools, path, at, value)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_replacing_the_total_can_still_introduce_a_real_error(tmp_path: Path) -> None:
    path = tmp_path / "ledger.xlsx"
    tools = _ledger(path)
    result = _update(tools, path, "D1", "=1/0")
    assert result["receipt"]["new_errors"] == ["Ledger!D1 #DIV/0!", "Ledger!D2 #DIV/0!"]
    assert load_workbook(path)["Ledger"]["D1"].value == "=1/0"
    values = load_workbook(path, data_only=True)["Ledger"]
    assert values["D1"].value == values["D2"].value == "#DIV/0!"


@pytest.mark.usefixtures("workbook_rebuild")
def test_rebuilding_a_guarded_copy_cannot_lose_an_index_cache(tmp_path: Path) -> None:
    from .test_xlsx_blocks import _with_sparklines

    source = tmp_path / "ledger.xlsx"
    _ledger(source)
    path = _with_sparklines(source)
    tools = _read_ledger(path)
    (tmp_path / "sparkline (coscribe).xlsx").write_bytes(source.read_bytes())
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="unverified at Ledger!D1"):
        _update(tools, path, "H3", "Revised")
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


_SINGLE_START = 'SUMIF(A4:A8,"OPEN",B4)'


def _orders(path: Path, total: str = _SINGLE_START) -> dict[str, Any]:
    from xlsxwriter import Workbook as CachedBook

    with CachedBook(path) as book:
        sheet = book.add_worksheet("Ledger")
        sheet.write_column("A4", ["OPEN", "CLOSED", "OPEN", "OPEN", "OPEN"])
        sheet.write_column("B4", [10, 19, 16, 41, 20])
        sheet.write_formula("D1", "=" + total, None, 87)
        sheet.write_formula("D2", "=D1*5", None, 435)
        sheet.write("H3", "Old synthetic label")
        sheet.set_column("H:H", 28)
        other = book.add_worksheet("Archive")
        other.hide()
        other.write_formula("C1", "=9*2", None, 18)
    return _read_ledger(path)


@pytest.mark.parametrize(
    ("total", "at", "value", "expected"),
    [
        (_SINGLE_START, "B7", 61, 107),
        (_SINGLE_START, "B5", 39, 87),
        (_SINGLE_START, "B8", 43.75, 110.75),
        (_SINGLE_START, "A5", "OPEN", 106),
        (_SINGLE_START, "H3", "New synthetic label", 87),
        ('SUMIF(A4:A8,"OPEN",B4:B8)', "B7", 61, 107),
        ('SUMIF(A4:A8,"OPEN",B4:B5)', "B7", 61, 107),
        ('IFERROR(sumif($A$4:$A$8, "OPEN", $B$4),87)', "B7", 61, 107),
    ],
)
def test_sumif_from_one_cell_updates_through_public_save(
    tmp_path: Path, total: str, at: str, value: Any, expected: float
) -> None:
    from xml.etree import ElementTree

    path = tmp_path / "orders.xlsx"
    tools = _orders(path, total)
    with ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    result = _update(tools, path, at, value)
    assert not result["saved_as_copy"] and result["recalc"]["total_errors"] == 0
    assert result["receipt"] == {
        "requested": [f"cell Ledger!{at}"],
        "allowed_consequences": (
            ["recalculated Ledger!D1", "recalculated Ledger!D2"] if expected != 87 else []
        ),
        "collateral": [],
    }
    sheet = "xl/worksheets/sheet1.xml"
    with ZipFile(path) as saved:
        assert saved.namelist() == list(parts)
        assert {name for name in parts if saved.read(name) != parts[name]} == {sheet}
        xml = ElementTree.fromstring(saved.read(sheet))
        for cell, text, number in [("D1", total, expected), ("D2", "D1*5", expected * 5)]:
            node = xml.find(f".//{{*}}c[@r='{cell}']")
            assert node is not None and node.get("t", "n") == "n"
            assert node.findtext("{*}f") == text
            assert float(node.findtext("{*}v") or "nan") == number
    values = load_workbook(path, data_only=True)
    assert [values["Ledger"][a].value for a in (at, "D1", "D2")] == [value, expected, expected * 5]
    assert values["Archive"].sheet_state == "hidden" and values["Archive"]["C1"].value == 18


@pytest.mark.parametrize("action", ["recalculate", "rebuild", "guarded copy"])
def test_unexpanded_sumif_cannot_publish_an_error_or_its_iferror_default(
    tmp_path: Path, action: str
) -> None:
    from .test_xlsx_blocks import _with_sparklines

    path = tmp_path / "orders.xlsx"
    tools = _orders(path, f"IFERROR({_SINGLE_START},87)" if action == "rebuild" else _SINGLE_START)
    if action == "guarded copy":
        path = _with_sparklines(path)
        tools = _read_ledger(path)
    path.with_name(f"{path.stem} (coscribe).xlsx").write_bytes(path.read_bytes())
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="unverified at Ledger!D1"):
        if action == "recalculate":
            tools["RecalculateSpreadsheet"](path=path.name)
        else:
            _update(tools, path, "B7", {"v": 61, "note": "Needs the rebuild"})
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_recalculation_still_accepts_a_complete_sum_range(tmp_path: Path) -> None:
    path = tmp_path / "orders.xlsx"
    tools = _orders(path, 'SUMIF(A4:A8,"OPEN",B4:B8)')
    assert tools["RecalculateSpreadsheet"](path=path.name)["total_errors"] == 0
    assert load_workbook(path, data_only=True)["Ledger"]["D2"].value == 435


def test_unverified_sumif_start_cannot_hide_in_iferror(tmp_path: Path) -> None:
    path = tmp_path / "orders.xlsx"
    tools = _orders(path, 'IFERROR(SUMIF(A4:A8,"OPEN",INDEX(B4:B8,1)),87)')
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified at Ledger!D1"):
        _update(tools, path, "B7", 61)
    assert path.read_bytes() == before
