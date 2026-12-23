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
