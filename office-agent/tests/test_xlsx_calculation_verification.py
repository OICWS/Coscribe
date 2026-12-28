"""Regression cases for the Excel verifier in #1549 stage 5a."""

from datetime import date, datetime
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904
from openpyxl.worksheet.table import Table

from coscribe.tools.office.xlsx import build_spreadsheet_tools, workbook_findings


def _seed(path: Path, *sheets: dict[str, int | str | tuple[str, str]]) -> None:
    """Seed native formula caches independently of the calculator being tested."""
    with ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    for i, cells in enumerate(sheets, 1):
        part = f"xl/worksheets/sheet{i}.xml"
        root = etree.fromstring(parts[part])
        for address, value in cells.items():
            cell = root.find(f".//{{*}}c[@r='{address}']")
            if isinstance(value, tuple):
                kind, stored = value
                cell.set("t", kind)
                cell.find("{*}v").text = stored
            else:
                cell.find("{*}v").text = str(value)
                if isinstance(value, str):
                    cell.set("t", "e")
        parts[part] = etree.tostring(root)
    with ZipFile(path, "w") as archive:
        for name, xml in parts.items():
            archive.writestr(name, xml)


def _write(path: Path, sheet: str, at: str, row: list[Any]) -> dict[str, Any]:
    tools = {t.__name__: t for t in build_spreadsheet_tools(path.parent)}
    return tools["WriteCells"](
        path=path.name, blocks=[{"sheet": sheet, "at": at, "rows": [row]}], overwrite=True
    )


@pytest.mark.parametrize("mac", [True, False])
@pytest.mark.usefixtures("workbook_rebuild")
def test_date_system_applies_to_functions_and_dependents(tmp_path: Path, mac: bool) -> None:
    path = tmp_path / "dates.xlsx"
    book = Workbook()
    if mac:
        book.epoch = CALENDAR_MAC_1904
    sheet = book.active
    day = date(2026, 12, 18)
    sheet["A2"], sheet["A3"] = day, 10
    sheet["B2"], sheet["C2"] = "=DATE(2026,12,18)", "=A2"
    sheet["B2"].number_format = sheet["C2"].number_format = "yyyy-mm-dd"
    sheet["D2"], sheet["E2"] = "=DAY(A2)", "=B2-C2"
    book.save(path)
    serial = 44912 if mac else 46374
    _seed(path, {"B2": serial, "C2": serial, "D2": 18, "E2": 0})
    before = path.read_bytes()
    if mac:
        with pytest.raises(ValueError, match="unverified.*Sheet!B2.*Sheet!D2.*Sheet!E2"):
            _write(path, "Sheet", "A3", [11])
        assert path.read_bytes() == before
    else:
        assert _write(path, "Sheet", "A3", [11])["receipt"]["allowed_consequences"] == []
    saved = load_workbook(path, data_only=True).active
    assert saved["A3"].value == (10 if mac else 11)
    assert saved["B2"].value.date() == saved["C2"].value.date() == day
    assert (saved["D2"].value, saved["E2"].value) == (18, 0)


@pytest.mark.parametrize("mac", [True, False])
def test_arithmetic_edits_save_in_both_date_systems(tmp_path: Path, mac: bool) -> None:
    path = tmp_path / "arithmetic.xlsx"
    book = Workbook()
    if mac:
        book.epoch = CALENDAR_MAC_1904
    book.active.append([7, "=A1*2"])
    book.save(path)
    _seed(path, {"B1": 14})

    result = _write(path, "Sheet", "A1", [8])
    assert result["receipt"]["allowed_consequences"] == ["recalculated Sheet!B1"]
    assert result["recalc"]["status"] == "success"
    assert load_workbook(path, data_only=True).active["B1"].value == 16
    assert load_workbook(path).epoch == book.epoch


def test_mac_calendar_refusal_is_limited_to_affected_cells(tmp_path: Path) -> None:
    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "mixed.xlsx"
    book = Workbook()
    book.epoch = CALENDAR_MAC_1904
    book.active.title = "Inputs"
    book.active.append([7, "=A1*2", date(2026, 12, 18), "=DATE(2026,12,18)"])
    summary = book.create_sheet("Summary")
    summary.append(
        [
            "=ROUND(SUM(Inputs!A1:B1),0)",
            "=Inputs!C1",
            "=Inputs!D1*2",
            "=DAY(Inputs!C1)",
            "=B1-C1",
            '=INDIRECT("Inputs!C1")',
        ]
    )
    book.save(path)
    _seed(path, {"B1": 14, "D1": 44912}, {"A1": 21, "B1": 44912, "C1": 89824, "D1": 18})
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified.*Inputs!D1") as refused:
        _write(path, "Inputs", "A1", [8])
    assert "Inputs!B1" not in str(refused.value)
    assert "Summary!A1" not in str(refused.value)
    assert path.read_bytes() == before

    report = recalculate(path)
    assert report["unchecked"]["cells"] == [
        "Inputs!D1",
        "Summary!B1",
        "Summary!C1",
        "Summary!D1",
        "Summary!E1",
        "Summary!F1",
    ]
    saved = load_workbook(path, data_only=True)
    assert saved["Inputs"]["D1"].value == 44912
    assert saved["Summary"]["D1"].value == 18


def _purchases(path: Path, headset: bool) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Requests"
    amount = "=[@Qty]*[@[Unit Cost]]"
    sheet.append(["ID", "Item", "Status", "Qty", "Unit Cost", "Amount"])
    sheet.append(["R-104", "Camera stand", "Approved", 2, 35, amount])
    sheet.append(["R-105", "Drive", "Pending", 3, 12, amount])
    if headset:
        sheet.append(["R-106", "Headset", "Approved", 4, 25, amount])
    sheet.append(["Total", None, None, None, None, "=SUBTOTAL(109,[Amount])"])
    sheet.add_table(Table(displayName="PurchaseRequests", ref=sheet.dimensions, totalsRowCount=1))
    summary = book.create_sheet("Summary")
    summary["B2"] = "=SUM(PurchaseRequests[Amount])"
    summary["B3"] = '=SUMIF(PurchaseRequests[Status],"Approved",PurchaseRequests[Amount])'
    summary.protection.sheet = True
    book.save(path)
    rows = {"F2": 70, "F3": 36}
    rows.update({"F4": 100, "F5": 206} if headset else {"F4": 106})
    _seed(path, rows, {"B2": 206, "B3": 170} if headset else {"B2": 106, "B3": 70})


def test_1904_date_warning_does_not_spread_to_independent_table_caches(tmp_path: Path) -> None:
    path = tmp_path / "purchases.xlsx"
    _purchases(path, False)
    book = load_workbook(path)
    book.epoch = CALENDAR_MAC_1904
    book["Summary"]["C1"] = date(2026, 12, 18)
    book["Summary"]["D1"] = "=C1"
    book.save(path)
    _seed(path, {"F2": 70, "F3": 36, "F4": 106}, {"B2": 106, "B3": 70, "D1": 44912})
    before = path.read_bytes()
    _, incomplete = workbook_findings(path)
    assert incomplete["some formulas"].startswith("Summary!D1:")
    assert path.read_bytes() == before


@pytest.mark.usefixtures("workbook_rebuild")
def test_unrelated_edit_keeps_structured_formula_caches(tmp_path: Path) -> None:
    path = tmp_path / "purchases.xlsx"
    _purchases(path, False)
    result = _write(path, "Requests", "B2", ["Tripod stand"])

    assert set(result["recalc"]["unchanged"]) == {
        "Requests!F2",
        "Requests!F3",
        "Requests!F4",
        "Summary!B2",
        "Summary!B3",
    }
    assert result["receipt"]["requested"] == ["cell Requests!B2"]
    assert result["receipt"]["allowed_consequences"] == ["width Requests!B"]
    book = load_workbook(path, data_only=True)
    assert book["Requests"]["B2"].value == "Tripod stand"
    assert [book["Requests"][f"F{i}"].value for i in range(2, 5)] == [70, 36, 106]
    assert [book["Summary"][address].value for address in ("B2", "B3")] == [106, 70]


@pytest.mark.parametrize("headset", [False, True])
def test_read_only_check_accepts_intact_table_caches(tmp_path: Path, headset: bool) -> None:
    path = tmp_path / "purchases.xlsx"
    _purchases(path, headset)
    before = path.read_bytes()
    findings, incomplete = workbook_findings(path)
    assert "some formulas" not in incomplete
    assert not any("#ERROR!" in finding["problem"] for finding in findings)
    assert path.read_bytes() == before


def test_unverified_table_totals_are_named_and_original_is_intact(tmp_path: Path) -> None:
    path = tmp_path / "purchases.xlsx"
    _purchases(path, True)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified") as refused:
        _write(path, "Requests", "C4", ["On Hold", 2])
    for where in ["Requests!F4", "Requests!F5", "Summary!B2", "Summary!B3"]:
        assert where in str(refused.value)
    assert "Requests!F2" not in str(refused.value)
    assert "Do not" in str(refused.value)
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_unresolved_table_reference_keeps_its_dependents_unverified(tmp_path: Path) -> None:
    path = tmp_path / "purchases.xlsx"
    _purchases(path, False)
    book = load_workbook(path)
    book["Requests"]["F2"] = "=[@Missing]*[@[Unit Cost]]"
    book.save(path)
    _seed(path, {"F2": 70, "F3": 36, "F4": 106}, {"B2": 106, "B3": 70})
    before = path.read_bytes()
    with pytest.raises(ValueError, match="Requests!F2.*Summary!B2.*Summary!B3"):
        _write(path, "Requests", "B2", ["Tripod stand"])
    assert path.read_bytes() == before
    assert "Requests!F2" in workbook_findings(path)[1]["some formulas"]


@pytest.mark.parametrize(
    ("formula", "keep"),
    [
        ("=SUM(Requests!$F$2:$F$3)", True),
        ("=Requests!F2*2", True),
        ('=SUMIF(PurchaseRequests[Status],"Approved",Requests!F2)', False),
        ('=SUM(PurchaseRequests[Amount])+INDIRECT("Requests!D3")', False),
        ("=SUM(PurchaseRequests[Amount])+SUM(A1:Z1048576)", False),
    ],
)
def test_static_ranges_can_depend_on_table_results(
    tmp_path: Path, formula: str, keep: bool
) -> None:
    from coscribe_xlsx import snapshot

    from coscribe.tools.office.xlsx.precedents import Precedents

    path = tmp_path / "purchases.xlsx"
    _purchases(path, False)
    book = load_workbook(path)
    book["Summary"]["B4"] = formula
    book.save(path)
    _seed(path, {"F2": 70, "F3": 36, "F4": 106}, {"B2": 106, "B3": 70, "B4": 106})
    before = snapshot(path, book)
    cell = book["Summary"]["B4"]
    assert Precedents(book, before, {}).unchanged(cell) is keep
    book["Requests"]["D2"] = 3
    assert not Precedents(book, before, {}).unchanged(cell)


def test_table_resize_or_visibility_change_invalidates_cached_totals(tmp_path: Path) -> None:
    from coscribe_xlsx import snapshot

    from coscribe.tools.office.xlsx.precedents import Precedents

    path = tmp_path / "purchases.xlsx"
    _purchases(path, False)
    book = load_workbook(path)
    before = snapshot(path, book)
    sheet = book["Requests"]
    sheet.row_dimensions[2].hidden = True
    assert not Precedents(book, before, {}).unchanged(sheet["F4"])
    sheet.row_dimensions[2].hidden = False
    sheet.tables["PurchaseRequests"].ref = "A1:F5"
    assert not Precedents(book, before, {}).unchanged(book["Summary"]["B2"])


def test_only_a_new_formula_error_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "ratios.xlsx"
    book = Workbook()
    book.active.append([2, "=4/A1", "=1/0"])
    book.save(path)
    _seed(path, {"B1": 2, "C1": "#DIV/0!"})
    quiet = _write(path, "Sheet", "D1", ["note"])
    assert quiet["receipt"]["allowed_consequences"] == []
    assert quiet["recalc"]["total_errors"] == 0
    update = _write(path, "Sheet", "A1", [4])
    assert update["receipt"]["allowed_consequences"] == ["recalculated Sheet!B1"]
    assert load_workbook(path, data_only=True).active["B1"].value == 1
    problem = _write(path, "Sheet", "A1", [0])
    assert problem["receipt"]["allowed_consequences"] == []
    assert problem["receipt"]["new_errors"] == ["Sheet!B1 #DIV/0!"]
    assert problem["recalc"]["error_locations"] == {"#DIV/0!": ["Sheet!B1"]}
    assert load_workbook(path, data_only=True).active["B1"].value == "#DIV/0!"
    recalc = next(
        t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "RecalculateSpreadsheet"
    )
    assert recalc(path=path.name)["error_locations"] == {"#DIV/0!": ["Sheet!B1", "Sheet!C1"]}


def test_staged_error_cache_does_not_pass_as_a_successful_recalculation(tmp_path: Path) -> None:
    from coscribe_xlsx import snapshot

    from coscribe.tools.office.xlsx.guard import WorkbookEdit

    path, stage = tmp_path / "purchases.xlsx", tmp_path / "candidate.xlsx"
    _purchases(path, False)
    before = path.read_bytes()
    book = load_workbook(path)
    edit = WorkbookEdit(path, "WriteCells")
    edit.scope.before = snapshot(path, book)
    edit.scope.requested.add(("Requests", "cell", "B2"))
    book["Requests"]["B2"] = "Tripod stand"
    book.save(stage)
    _seed(stage, {"F2": 70, "F3": 36, "F4": 106}, {"B2": "#ERROR!", "B3": 70})

    with pytest.raises(ValueError, match="unverified.*Summary!B2"):
        edit.verify(stage, load_workbook(stage), {"status": "success"})
    assert path.read_bytes() == before


def test_long_table_does_not_hide_the_unverified_summary(tmp_path: Path) -> None:
    path = tmp_path / "purchases.xlsx"
    _purchases(path, False)
    book = load_workbook(path)
    sheet = book["Requests"]
    for i in range(4, 30):
        sheet[f"F{i}"] = "=[@Qty]*[@[Unit Cost]]"
    sheet["F30"] = "=SUBTOTAL(109,[Amount])"
    sheet.tables["PurchaseRequests"].ref = sheet.dimensions
    book.save(path)
    before = path.read_bytes()
    recalc = next(
        t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "RecalculateSpreadsheet"
    )
    with pytest.raises(ValueError, match="unverified.*Summary!B2.*Summary!B3.*11 more"):
        recalc(path=path.name)
    assert path.read_bytes() == before


@pytest.mark.parametrize("tool", ["write", "recalculate"])
@pytest.mark.parametrize(
    ("cached", "value"),
    [(("n", "42"), 42), (("str", "saved text"), "saved text"), (("b", "1"), True)],
    ids=["number", "text", "boolean"],
)
@pytest.mark.usefixtures("workbook_rebuild")
def test_refuses_to_replace_saved_value_with_new_name_error(
    tmp_path: Path, tool: str, cached: tuple[str, str], value: Any
) -> None:
    path = tmp_path / "custom.xlsx"
    book = Workbook()
    book.active.append([2, "=CUSTOMDOUBLE(A1)", "old label"])
    book.save(path)
    _seed(path, {"B1": cached})
    before = path.read_bytes()
    assert load_workbook(path, data_only=True).active["B1"].value == value

    with pytest.raises(ValueError, match=r"Formula value unverified at Sheet!B1.*#NAME\?"):
        if tool == "write":
            _write(path, "Sheet", "C1", ["new label"])
        else:
            recalc = next(
                t
                for t in build_spreadsheet_tools(tmp_path)
                if t.__name__ == "RecalculateSpreadsheet"
            )
            recalc(path=path.name)

    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("existing_copy", [False, True])
@pytest.mark.usefixtures("workbook_rebuild")
def test_unverified_name_error_prevents_a_guarded_copy(tmp_path: Path, existing_copy: bool) -> None:
    from .test_xlsx_blocks import _table, _with_sparklines

    seed = _table(tmp_path / "table.xlsx")
    book = load_workbook(seed)
    book["Data"]["D2"] = "=CUSTOMDOUBLE(B2)"
    book.save(seed)
    path = _with_sparklines(seed)
    _seed(path, {"D2": 3000})
    copy = tmp_path / "sparkline (coscribe).xlsx"
    if existing_copy:
        copy.write_bytes(seed.read_bytes())

    before = {item.name: item.read_bytes() for item in tmp_path.iterdir()}
    with pytest.raises(ValueError, match=r"Formula value unverified at Data!D2.*#NAME\?"):
        _write(path, "Data", "A2", ["Updated rent"])

    assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == before
    assert not (tmp_path / "sparkline (coscribe 2).xlsx").exists()


def test_name_error_guard_does_not_depend_on_the_capped_preview(tmp_path: Path) -> None:
    from shutil import copyfile

    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "many.xlsx"
    book = Workbook()
    for _ in range(25):
        book.active.append(["=NOSUCHFN(1)"])
    protected = book.create_sheet("Last worksheet")
    protected["A1"] = "=CUSTOMDOUBLE(21)"
    book.save(path)
    _seed(path, {}, {"A1": 42})
    preview = tmp_path / "preview.xlsx"
    copyfile(path, preview)
    recalc = recalculate(preview)
    assert recalc["total_errors"] == 26
    assert len(recalc["error_locations"]["#NAME?"]) == 20
    assert "Last worksheet!A1" not in recalc["error_locations"]["#NAME?"]
    preview.unlink()
    before = path.read_bytes()

    with pytest.raises(ValueError, match=r"Formula value unverified at Last worksheet!A1.*#NAME\?"):
        _write(path, "Last worksheet", "B1", ["new label"])

    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_refuses_a_name_error_from_an_unchanged_conditional_formula(tmp_path: Path) -> None:
    # A legitimate input can activate a previously unused name. A same-formula
    # name failure cannot be verified without going beyond the staged workbook.
    from coscribe.tools.office.xlsx.calc import evaluate

    path = tmp_path / "conditional.xlsx"
    book = Workbook()
    book.active.append([0, "=IF(A1=1,MissingAuditRate,42)"])
    book.save(path)
    _seed(path, {"B1": 42})
    before = path.read_bytes()
    assert evaluate(path) == ({"Sheet": {"B1": 42.0}}, [], None)
    comparison = tmp_path / "switch.xlsx"
    book.active["A1"] = 1
    book.save(comparison)
    assert evaluate(comparison) == ({"Sheet": {"B1": "#NAME?"}}, [], None)
    comparison.unlink()

    with pytest.raises(ValueError, match=r"Formula value unverified at Sheet!B1.*#NAME\?"):
        _write(path, "Sheet", "A1", [1])

    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("cached", [None, "#NAME?", 42], ids=["unseeded", "existing-error", "edit"])
def test_name_errors_outside_the_saved_unchanged_formula_guard(
    tmp_path: Path, cached: int | str | None
) -> None:
    path = tmp_path / "outside.xlsx"
    book = Workbook()
    book.active.append([2, "=CUSTOMDOUBLE(A1)", "old label"])
    book.save(path)
    if cached is not None:
        _seed(path, {"B1": cached})
    if cached == 42:
        result = _write(path, "Sheet", "B1", ["=NOSUCHFN(A1)"])
    else:
        result = _write(path, "Sheet", "C1", ["new label"])
    if cached == "#NAME?":
        assert "new_errors" not in result["receipt"]
    else:
        assert result["receipt"]["new_errors"] == ["Sheet!B1 #NAME?"]
    assert load_workbook(path, data_only=True).active["B1"].value == "#NAME?"


def _criteria_book(path: Path, *, short: bool = True, cached: bool = True) -> None:
    book = Workbook()
    sheet = book.active
    sheet.append(["Skip", 1, "<>Skip"])
    sheet.append(["7", 2, "Skip"])
    sheet.append(["Keep", 4])
    sheet["D1"] = '=SUMIF(A1:A3,"<>Skip",B1:B3)'
    sheet["D2"] = '=SUMIFS(B1:B3,A1:A3,"<>sKiP")'
    sheet["D3"] = '=COUNTIF(A1:A3,"<>Skip")'
    sheet["D4"] = '=COUNTIFS(A1:A3,"<>Skip")'
    sheet["D5"] = "=D1*10+D3"
    sheet["D6"] = "=SUMIF(A1:A3,C1,B1:B3)"
    sheet["D7"] = '=COUNTIFS(A1:A3,"<>"&C2)'
    sheet["D8"] = '=SUMIFS(B1:B3,A1:A3,"<>Skip",B1:B3,">0")'
    sheet["D9"] = '=COUNTIFS(B1:B3,">0",A1:A3,"<>Skip")'
    if short:
        sheet["D10"] = '=SUMIF(A1:A3,"<>Skip",B1)'
        sheet["D11"] = '=SUMIF(A1:A3,"<>Skip",B1:B2)'
    sheet["G1"] = "before"
    book.create_sheet("Archive")["A1"] = "=3*19"
    book.save(path)
    results = [6, 6, 2, 2, 62, 6, 2, 6, 2] + ([6, 6] if short else [])
    _seed(path, {f"D{i}": v for i, v in enumerate(results, 1)} if cached else {}, {"A1": 57})


@pytest.mark.parametrize("value", [7, 0, -1.25, True, False, None, "=3+4", '=""', "=1/0"])
def test_text_inequality_save_and_reopen(tmp_path: Path, value: Any) -> None:
    from coscribe.tools.files import build_file_tools

    path = tmp_path / "ledger.xlsx"
    _criteria_book(path)
    before = [c.value for c in load_workbook(path).active["D"]]
    with ZipFile(path) as archive:
        original = {
            n: archive.read(n) for n in archive.namelist() if n != "xl/worksheets/sheet1.xml"
        }
    tools = {
        t.__name__: t
        for t in build_file_tools(tmp_path, office_tools=build_spreadsheet_tools(tmp_path))
    }
    tools["Read"](path=path.name, sheet="Sheet")
    report = tools["WriteCells"](
        path=path.name, blocks=[{"sheet": "Sheet", "at": "A2", "rows": [[value]]}], overwrite=True
    )
    assert report["receipt"]["collateral"] == []
    assert report["recalc"]["total_errors"] == int(value == "=1/0")
    assert [c.value for c in load_workbook(path).active["D"]] == before
    assert [c.value for c in load_workbook(path, data_only=True).active["D"]] == [
        6,
        6,
        2,
        2,
        62,
        6,
        2,
        6,
        2,
        6,
        6,
    ]
    with ZipFile(path) as archive:
        assert {
            n: archive.read(n) for n in archive.namelist() if n != "xl/worksheets/sheet1.xml"
        } == original


@pytest.mark.parametrize("cached", [True, False])
def test_text_inequality_amount_and_missing_cache(tmp_path: Path, cached: bool) -> None:
    path = tmp_path / "ledger.xlsx"
    _criteria_book(path, cached=cached)
    _write(path, "Sheet", "A2", [7, 12])
    assert [c.value for c in load_workbook(path, data_only=True).active["D"]] == [
        16,
        16,
        2,
        2,
        162,
        16,
        2,
        16,
        2,
        16,
        16,
    ]
    _write(path, "Sheet", "G1", ["after"])
    assert load_workbook(path, data_only=True).active["D5"].value == 162
    _write(path, "Sheet", "B2", ["=1/0"])
    assert load_workbook(path, data_only=True).active["D1"].value == "#DIV/0!"


def test_text_inequality_recalculation_and_unexpanded_guard(tmp_path: Path) -> None:
    path = tmp_path / "ledger.xlsx"
    recalc = next(
        t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "RecalculateSpreadsheet"
    )
    for short in (False, True):
        _criteria_book(path, short=short)
        book = load_workbook(path)
        book.active["A2"] = 7
        book.save(path)
        if short:
            before = path.read_bytes()
            with pytest.raises(ValueError, match="unverified.*D10"):
                recalc(path=path.name)
            assert path.read_bytes() == before
        else:
            assert recalc(path=path.name)["status"] == "success"
            assert [c.value for c in load_workbook(path, data_only=True).active["D"]] == [
                6,
                6,
                2,
                2,
                62,
                6,
                2,
                6,
                2,
            ]


@pytest.mark.usefixtures("workbook_rebuild")
def test_text_inequality_full_rebuild(tmp_path: Path) -> None:
    path = tmp_path / "ledger.xlsx"
    _criteria_book(path, short=False)
    _write(path, "Sheet", "A2", [7])
    assert load_workbook(path, data_only=True).active["D5"].value == 62


def test_text_inequality_numeric_and_wildcard_controls(tmp_path: Path) -> None:
    path = tmp_path / "ledger.xlsx"
    book = Workbook()
    for i in range(1, 4):
        book.active.append([i, i * 10])
    book.save(path)
    _write(
        path,
        "Sheet",
        "D1",
        [
            '=SUMIF(A1:A3,"<>x",B1:B3)',
            '=COUNTIFS(A1:A3,"<>x")',
            '=SUMIF(A1:A3,"<>x")',
            '=COUNTIF(A1:A3,"<>")',
            '=SUMIF(A1:A3,"<>2",B1:B3)',
            '=COUNTIF(A1:A3,"<>*")',
            '=IFERROR(COUNTIF(A1:A3,"<>x"),0)*2',
        ],
    )
    assert [c.value for c in load_workbook(path, data_only=True).active[1][3:]] == [
        60,
        3,
        6,
        3,
        40,
        3,
        6,
    ]


def test_text_inequality_filters_amounts_without_coercion(tmp_path: Path) -> None:
    path = tmp_path / "mixed.xlsx"
    book = Workbook()
    sheet = book.active
    for r in [["SKIP", "#DIV/0!"], [1, True], [2, "8"], [3, None], [4, 19]]:
        sheet.append(r)
    book.save(path)
    _write(
        path,
        "Sheet",
        "D1",
        [
            '=SUMIF($A$1:$A$5,"<>Skip",$B$1:$B$5)',
            '=SUMIFS(B1:B5,A1:A5,"<>Skip",B1:B5,">0")',
            '=COUNTIFS(A1:A5,"<>Skip",B1:B5,">0")',
            '=COUNTIF(A1:A5,"<>Skip")+COUNTIF(A1:A5,"<>Other")',
        ],
    )
    assert [c.value for c in load_workbook(path, data_only=True).active[1][3:]] == [19, 19, 1, 9]


def test_text_inequality_unsafe_combination_protects_dependents(tmp_path: Path) -> None:
    path = tmp_path / "ledger.xlsx"
    book = Workbook()
    sheet = book.active
    for row in [["Skip", "Yes"], ["7", "Yes"], ["Keep", "Yes"]]:
        sheet.append(row)
    sheet["D1"] = '=IFERROR(COUNTIFS(A1:A3,"<>Skip",B1:B3,"Y*"),0)'
    sheet["E1"] = "=D1*10"
    book.save(path)
    _seed(path, {"D1": 2, "E1": 20})
    _write(path, "Sheet", "G1", ["after"])
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified.*D1.*E1"):
        _write(path, "Sheet", "A2", [7])
    assert path.read_bytes() == before
    _write(path, "Sheet", "A2", ["Skip"])
    assert load_workbook(path, data_only=True).active["E1"].value == 10


def test_text_inequality_preserves_other_predicates(tmp_path: Path) -> None:
    from coscribe.tools.office.xlsx.calc_limits import _conditions

    book = Workbook()
    book.active["A1"] = 7
    for criterion in (
        '"<>TRUE"',
        '"<>false"',
        '"<>#N/A"',
        '"<>2.5"',
        '"<>1E3"',
        '"<>2025-02-01"',
        '"<>1.2E+3"',
        '"<>Q1-20*"',
        '"<>Sk~*"',
        '"<>Sk*"',
        '"<>S?ip"',
        '"<>"',
        '">0"',
        "7",
        "C1",
        'IF(1,"x","y")',
    ):
        text = f"SUMIF(A1:A3,{criterion},B1:B3)"
        assert _conditions(book, "Sheet", text) == text
    quoted = '="COUNTIF(A1:A3,""<>Skip"")"'
    assert _conditions(book, "Sheet", quoted[1:]) == quoted[1:]


@pytest.mark.parametrize("cached", [True, False])
def test_unequal_ifs_ranges_save_excel_errors_and_keep_short_sumif(
    tmp_path: Path, cached: bool
) -> None:
    from coscribe.tools.files import build_file_tools

    path = tmp_path / "ledger.xlsx"
    book = Workbook()
    sheet = book.active
    for amount in (1, 2, 4):
        sheet.append(["Keep", amount])
    formulas = [
        '=SUMIF(A1:A3,"Keep",B1:B2)',
        '=SUMIFS(B1:B2,A1:A3,"Keep")',
        '=COUNTIFS(A1:A3,"Keep",B1:B2,">0")',
        '=SUMIFS(B1:B3,A1:A3,"Keep",B1:B2,">0")',
        '=SUMIF(A1:A3,"Keep",B1)',
        '=SUMIFS(B1:B3,A1:A3,"Keep")',
        '=COUNTIFS(A1:A3,"Keep",B1:B3,">0")',
        "=E1*5",
        '=IFERROR(COUNTIFS(A1:A3,"Keep",B1:B2,">0"),I1)',
    ]
    for col, formula in enumerate(formulas, 4):
        sheet.cell(1, col, formula)
    book.create_sheet("Archive")["A1"] = "=3*19"
    book.save(path)
    errors = ["#VALUE!"] * 3
    initial = [7, *errors, 7, 7, 3, "#VALUE!", 7]
    caches = {f"{col}1": v for col, v in zip("DEFGHIJKL", initial, strict=True)}
    _seed(path, caches if cached else {}, {"A1": 57})
    with ZipFile(path) as archive:
        original = {
            n: archive.read(n) for n in archive.namelist() if n != "xl/worksheets/sheet1.xml"
        }
    tools = {
        t.__name__: t
        for t in build_file_tools(tmp_path, office_tools=build_spreadsheet_tools(tmp_path))
    }
    tools["Read"](path=path.name, sheet="Sheet")
    result = tools["WriteCells"](
        path=path.name, blocks=[{"sheet": "Sheet", "at": "B2", "rows": [[12]]}], overwrite=True
    )
    assert result["receipt"]["collateral"] == []
    assert [c.value for c in load_workbook(path).active[1][3:]] == formulas
    saved = load_workbook(path, data_only=True)
    assert [c.value for c in saved.active[1][3:]] == [17, *errors, 17, 17, 3, "#VALUE!", 17]
    assert all(saved.active[cell].data_type == "e" for cell in ("E1", "F1", "G1", "K1"))
    assert result["recalc"]["total_errors"] == (0 if cached else 4)
    with ZipFile(path) as archive:
        assert {
            n: archive.read(n) for n in archive.namelist() if n != "xl/worksheets/sheet1.xml"
        } == original


@pytest.mark.parametrize("recalculate", [False, True])
@pytest.mark.usefixtures("workbook_rebuild")
def test_ifs_range_dimensions_on_rebuild_and_recalculation(
    tmp_path: Path, recalculate: bool
) -> None:
    path = tmp_path / "totals.xlsx"
    book = Workbook()
    sheet = book.active
    for value, amount in [("Skip", 1), (7, 2), ("Keep", 4)]:
        sheet.append([value, amount])
    sheet["D1"] = '=SUMIFS(B1:B3,A1:A3,"<>Skip",B1:B2,">0")'
    sheet["D2"] = '=COUNTIFS(A1:A3,"<>Skip",B1:B2,">0")'
    sheet["D3"] = '=SUMIFS(B1:B3,A1:A3,"<>Skip",B1:B3,">0")'
    sheet["D4"] = '=COUNTIFS(A1:A3,"<>Skip",B1:B3,">0")'
    sheet["D5"] = "=IFERROR(sUmIfS($B$1:$B$3,'Other sheet'!A1:C1,1),42)"
    book.create_sheet("Other sheet").append([1, 1, 1])
    book.save(path)
    if recalculate:
        recalc = next(
            t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "RecalculateSpreadsheet"
        )
        recalc(path=path.name)
    else:
        _write(path, "Sheet", "A2", [8])
    assert [c.value for c in load_workbook(path, data_only=True).active["D"]] == [
        "#VALUE!",
        "#VALUE!",
        6,
        2,
        42,
    ]


def test_ifs_shape_check_requires_static_rectangles() -> None:
    from coscribe.tools.office.xlsx.calc_limits import _conditions

    book = Workbook()
    for formula in (
        "SUMIFS(B1:B3,OFFSET(A1,0,0,3),1)",
        "SUMIFS(,A1:A2,1,B1:B3,2)",
        "COUNTIFS(A1:A3,1,Inputs,2)",
        "SUMIFS(B1:B3,Missing!A1:A2,1)",
        "SUMIFS(A1:B3,D2:E4,1)",
        "COUNTIFS(A1:A3,1)",
        '"SUMIFS(A1:A2,B1:B3,1)"',
    ):
        assert _conditions(book, "Sheet", formula) == formula


def test_recalculate_numeric_codes_preserves_date_and_number_filters(tmp_path: Path) -> None:
    path = tmp_path / "identifiers.xlsx"
    book = Workbook()
    sheet = book.active
    labels = ["2026-001", "001-2026", "2026-123", "2026/001", "123-456-789", "1.2.3.4"]
    for i, label in enumerate(labels, 1):
        sheet.append([label, 1, f'=SUMIF(A1:A7,"<>"&A{i},B1:B7)'])
    sheet.append([1002, 3])
    sheet["D1"], sheet["D2"] = date(2026, 1, 2), date(2026, 2, 1)
    sheet["D3"] = "2026-01-02"  # The same spelling outside the compared range is harmless.
    sheet["E1"] = '=COUNTIF(D1:D2,"<>2026-01-02")'
    sheet["E2"] = '=COUNTIF(D1:D2,"<>2/1/2026")'
    sheet["E3"] = '=COUNTIF(B1:B7,"<>1.0")'
    sheet["E4"] = '=COUNTIF(A1:A6,"<>2026-*")'
    sheet["E5"] = '=SUMIF(A1:A7,"<>2026-001",B1:B7)*2'
    book.save(path)

    tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    tools["RecalculateSpreadsheet"](path=path.name)
    saved = load_workbook(path, data_only=True).active
    assert [c.value for c in saved["C"][:6]] == [8] * 6
    assert [c.value for c in saved["E"][:5]] == [1, 1, 1, 4, 16]


@pytest.mark.parametrize("label", ["2026-01", "1-2", "2026-01-02", "000123", "2026.001"])
def test_ambiguous_numeric_label_does_not_overwrite_caches(tmp_path: Path, label: str) -> None:
    path = tmp_path / "labels.xlsx"
    book = Workbook()
    for row in [(label, 1), (1002, 2), ("Keep", 4), (1004, 10)]:
        book.active.append(row)
    book.active["C1"] = f'=SUMIF(A1:A4,"<>{label}",B1:B4)'
    book.active["C2"] = "=IFERROR(C1,0)*2"
    book.save(path)
    _seed(path, {"C1": 16, "C2": 32})
    _write(path, "Sheet", "H3", ["note"])
    assert load_workbook(path, data_only=True).active["C2"].value == 32
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified.*Sheet!C1"):
        _write(path, "Sheet", "B2", [3])
    assert path.read_bytes() == before


def test_computed_text_label_in_other_sheet_refuses_recalculation(tmp_path: Path) -> None:
    path = tmp_path / "computed.xlsx"
    book = Workbook()
    book.active.title = "Codes"
    book.active["A1"], book.active["A2"] = '="2026.001"', 1002
    book.create_sheet("Report")["B1"] = '=COUNTIF(Codes!A1:A2,"<>2026.001")'
    book.save(path)
    before = path.read_bytes()
    tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    with pytest.raises(ValueError, match="unverified.*Report!B1"):
        tools["RecalculateSpreadsheet"](path=path.name)
    assert path.read_bytes() == before


def test_recalculate_code_exclusions_and_real_dates(tmp_path: Path) -> None:
    path = tmp_path / "codes.xlsx"
    book = Workbook()
    sheet = book.active
    for i, label in enumerate(["Q1-2026", "A1-2", "v1.2", "Rev 3.1", "1/2 pack", "版本2.3"], 1):
        sheet.append([label, 10, f'=SUMIF(A{i}:A7,"<>{label}",B{i}:B7)'])
    sheet.append([123, 3])
    sheet["D1"], sheet["D2"] = date(2025, 2, 1), date(2025, 2, 2)
    sheet["E1"] = '=COUNTIF(D1:D2,"<>2025-02-01")'
    sheet["E2"] = '=COUNTIF(D1:D2,"<>2/1/2025")'
    sheet["E3"] = '=COUNTIF(B1:B7,"<>10.0")'
    sheet["E4"] = '=COUNTIF(A1:A6,"<>Q1-20*")'
    sheet["E5"] = '=SUMIF(A1:A7,"<>"&A1,B1:B7)'
    book.save(path)
    tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    tools["RecalculateSpreadsheet"](path=path.name)
    saved = load_workbook(path, data_only=True).active
    assert [c.value for c in saved["C"][:6]] == [53, 43, 33, 23, 13, 3]
    assert [c.value for c in saved["E"][:5]] == [1, 1, 1, 5, 53]


@pytest.mark.parametrize("cached", [True, False])
@pytest.mark.parametrize(
    ("label", "codes"),
    [("Skip", (7, 8)), ("INV-2026-001", (1002, 1004)), ("2026-001", (1002, 1004))],
)
def test_text_exclusion_all_aggregates_save_and_reopen(
    tmp_path: Path, cached: bool, label: str, codes: tuple[int, int]
) -> None:
    from coscribe.tools.files import build_file_tools

    path = tmp_path / "ledger.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["Group", "Amount"])
    for row in [(label, 1), (codes[0], 2), ("Keep", 4), (codes[1], 10)]:
        sheet.append(row)
    criterion = f'"<>{label}"'
    formulas = [
        f'=AVERAGEIF(A2:A5,{criterion},B2:B5)',
        f'=AVERAGEIFS(B2:B5,A2:A5,{criterion})',
        f'=_xlfn.MAXIFS(B2:B5,A2:A5,{criterion})',
        f'=_xlfn.MINIFS(B2:B5,A2:A5,{criterion})',
        f'=SUMIF(A2:A5,{criterion},B2:B5)',
        f'=SUMIFS(B2:B5,A2:A5,{criterion})',
        f'=COUNTIF(A2:A5,{criterion})',
        f'=COUNTIFS(A2:A5,{criterion})',
        "=D1*3",
        "=D2+D3-D4",
        "=SUM(B2:B5)",
    ]
    for i, formula in enumerate(formulas, 1):
        sheet[f"D{i}"] = formula
    book.create_sheet("Archive")["A1"] = "=3*19"
    book.save(path)
    before = [16 / 3, 16 / 3, 10, 2, 16, 16, 3, 3, 16, 16 / 3 + 8, 17]
    caches = {f"D{i}": ("n", str(v)) for i, v in enumerate(before, 1)}
    _seed(path, caches if cached else {}, {"A1": 57})
    with ZipFile(path) as z:
        unchanged = {n: z.read(n) for n in z.namelist() if n != "xl/worksheets/sheet1.xml"}
    tools = {
        t.__name__: t
        for t in build_file_tools(tmp_path, office_tools=build_spreadsheet_tools(tmp_path))
    }
    tools["Read"](path=path.name, sheet="Sheet")
    report = tools["WriteCells"](
        path=path.name, blocks=[{"sheet": "Sheet", "at": "B3", "rows": [[3]]}], overwrite=True
    )
    assert report["receipt"]["requested"] == ["cell Sheet!B3"]
    assert report["receipt"]["collateral"] == []
    assert report["recalc"]["total_errors"] == 0
    saved = load_workbook(path, data_only=True)
    assert saved.active["B3"].value == 3
    assert [c.value for c in saved.active["D"]] == pytest.approx(
        [17 / 3, 17 / 3, 10, 3, 17, 17, 3, 3, 17, 17 / 3 + 7, 18]
    )
    assert [c.value for c in load_workbook(path).active["D"]] == formulas
    with ZipFile(path) as z:
        assert {n: z.read(n) for n in z.namelist() if n != "xl/worksheets/sheet1.xml"} == unchanged


@pytest.mark.parametrize(
    ("amounts", "expected"),
    [
        ([-3, -4, -8], [-5, -5, -3, -8]),
        ([None, "8", 0], [0, 0, 0, 0]),
        ([None, "8", None], ["#DIV/0!", "#DIV/0!", 0, 0]),
        (["=1/0", 2, 4], ["#DIV/0!"] * 4),
    ],
)
def test_text_exclusion_only_matching_numbers_count(
    tmp_path: Path, amounts: list[Any], expected: list[Any]
) -> None:
    path = tmp_path / "amounts.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["SKIP", "=1/0", "<>skip"])
    for i, amount in enumerate(amounts):
        sheet.append([i, amount])
    book.save(path)
    _write(
        path,
        "Sheet",
        "D1",
        [
            "=AVERAGEIF(A1:A4,C1,B1:B4)",
            '=AVERAGEIFS(B1:B4,A1:A4,"<>"&A1)',
            '=MAXIFS(B1:B4,A1:A4,"<>Skip")',
            '=MINIFS(B1:B4,A1:A4,"<>Skip")',
        ],
    )
    assert [c.value for c in load_workbook(path, data_only=True).active[1][3:]] == expected
    assert load_workbook(path).active["F1"].value == '=_xlfn.MAXIFS(B1:B4,A1:A4,"<>Skip")'


@pytest.mark.parametrize("recalculate", [True, False])
@pytest.mark.usefixtures("workbook_rebuild")
def test_text_exclusion_rebuild_and_recalculate(tmp_path: Path, recalculate: bool) -> None:
    path = tmp_path / "filters.xlsx"
    book = Workbook()
    sheet = book.active
    for row in [("Skip", 1, "Y"), (7, 3, "yes"), ("Keep", 4, "No"), (8, 11, "Yes")]:
        sheet.append(row)
    sheet["D1"] = '=AVERAGEIF(A1:A4,"<>Skip")'
    sheet["D2"] = '=AVERAGEIF(A1:A4,"<>Skip",B1)'
    sheet["D3"] = '=AVERAGEIFS(B1:B4,A1:A4,"<>Skip",C1:C4,"Yes")'
    sheet["D4"] = '=_xlfn.MAXIFS(B1:B4,B1:B4,"<10",A1:A4,"<>Skip")'
    sheet["D5"] = '=_xlfn.MINIFS(B1:B4,A1:A4,"<>Skip",A1:A4,"<>Keep")'
    sheet["D6"] = '=IFERROR(AVERAGEIFS(B2,A2,"<>Skip",B2,">30"),55)'
    sheet["D7"] = '=_xlfn.MINIFS(B2,A2,"<>Skip",B2,">30")'
    sheet["D8"] = '=_xlfn.MAXIFS(B1:B2,A1:A4,"<>Skip")'
    sheet["D9"] = '=AVERAGEIF(A1:A4,"<>"&G1,B1:B4)'
    book.save(path)
    if recalculate:
        recalc = next(
            t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "RecalculateSpreadsheet"
        )
        recalc(path=path.name)
    else:
        _write(path, "Sheet", "B2", [3])
    assert [c.value for c in load_workbook(path, data_only=True).active["D"]] == [
        7.5,
        6,
        7,
        4,
        3,
        55,
        0,
        "#VALUE!",
        4.75,
    ]


@pytest.mark.parametrize("criterion", ['"<>"&LOWER("Skip")', "C1"])
def test_text_exclusion_unverified_formula_cannot_publish(tmp_path: Path, criterion: str) -> None:
    path = tmp_path / "unknown.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["Skip", 11, '="<>"&LOWER(C2)'])
    sheet.append([7, 5, "Skip"])
    sheet["D1"] = f"=AVERAGEIF(A1:A2,{criterion},B1:B2)"
    sheet["D2"] = "=IFERROR(D1,0)*10"
    book.save(path)
    _seed(path, {"C1": ("str", "<>skip"), "D1": 5, "D2": 50})
    _write(path, "Sheet", "G1", ["note"])
    assert load_workbook(path, data_only=True).active["D2"].value == 50
    if criterion == "C1":
        # C1 keeps its known text until the edit reaches its input.
        _write(path, "Sheet", "B2", [12])
        assert load_workbook(path, data_only=True).active["D2"].value == 120
    original = path.read_bytes()
    with pytest.raises(ValueError, match="unverified.*D1.*D2"):
        _write(path, "Sheet", "B2", [13, "Other"])
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "formula",
    [
        '=AVERAGEIF(A2:A5,"<>Skip",B2)',
        '=AVERAGEIFS(B2:B5,A2:A5,"<>Skip")',
        '=_xlfn.MAXIFS(B2:B5,A2:A5,"<>Skip")',
        '=_xlfn.MINIFS(B2:B5,A2:A5,"<>Skip")',
    ],
)
@pytest.mark.parametrize("amount", [True, "=FALSE()"])
def test_boolean_amount_cannot_publish_a_conditional_number(
    tmp_path: Path, formula: str, amount: Any
) -> None:
    from coscribe.tools.files import build_file_tools

    path = tmp_path / "amounts.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["Group", "Amount"])
    for row in [("Skip", 1), (7, 2), ("Keep", 4), (8, 7)]:
        sheet.append(row)
    sheet["D1"], sheet["D2"] = formula, "=IFERROR(D1,0)*10"
    book.create_sheet("Archive")["A1"] = "=3*19"
    book.save(path)
    _seed(path, {}, {"A1": 57})
    original = path.read_bytes()
    tools = {
        t.__name__: t
        for t in build_file_tools(tmp_path, office_tools=build_spreadsheet_tools(tmp_path))
    }
    tools["Read"](path=path.name, sheet="Sheet")
    with pytest.raises(ValueError, match="unverified.*Sheet!D1.*Sheet!D2"):
        tools["WriteCells"](
            path=path.name,
            blocks=[{"sheet": "Sheet", "at": "B3", "rows": [[amount]]}],
            overwrite=True,
        )
    assert path.read_bytes() == original


def test_excluded_boolean_amounts_and_boolean_conditions_still_save(tmp_path: Path) -> None:
    path = tmp_path / "filtered.xlsx"
    book = Workbook()
    sheet = book.active
    for row in [("Skip", "=TRUE()", 1), (True, 2, 2), (False, 8, 3), (7, 12, 4)]:
        sheet.append(row)
    sheet["D1"] = '=AVERAGEIF(A1:A4,"<>Skip",B1:B4)'
    sheet["D2"] = '=_xlfn.MAXIFS(B1:B4,A1:A4,"<>Skip")'
    sheet["D3"] = '=_xlfn.MINIFS(B1:B4,A1:A4,"<>Skip")'
    sheet["D4"] = '=AVERAGEIFS(B1:B4,A1:A4,"<>Other",C1:C4,">1")'
    sheet["D5"] = '=SUMIF(A1:A4,"<>Other",B1:B4)'
    sheet["D6"] = '=SUMIFS(B1:B4,A1:A4,"<>Other")'
    book.save(path)
    assert _write(path, "Sheet", "B2", [4])["recalc"]["total_errors"] == 0
    assert [c.value for c in load_workbook(path, data_only=True).active["D"]] == [
        8,
        12,
        4,
        8,
        24,
        24,
    ]


def test_boolean_amount_is_checked_after_calculation_on_another_sheet(tmp_path: Path) -> None:
    path = tmp_path / "recalculate.xlsx"
    book = Workbook()
    data = book.create_sheet("Raw data")
    data.append(["Skip", 1])
    data.append([7, "=A2>0"])
    book.active["D1"] = "=AVERAGEIF('Raw data'!A1:A2,\"<>Skip\",'Raw data'!B1)"
    book.save(path)
    original = path.read_bytes()
    recalc = next(
        t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "RecalculateSpreadsheet"
    )
    with pytest.raises(ValueError, match="unverified.*Sheet!D1"):
        recalc(path=path.name)
    assert path.read_bytes() == original


@pytest.mark.parametrize("operation", ["write", "recalculate", "candidate"])
@pytest.mark.parametrize(
    ("label", "cell_label"),
    [
        ("+1-555-1234", "+1-555-1234"),
        ("(555) 123-4567", "(555) 123-4567"),
        ("1 555-1234", "1 555-1234"),
        ("1,000-2,000", "1,000-2,000"),
        ("50-60%", "50-60%"),
        ("9:00-17:30", "9:00-17:30"),
        ("#12-3", "#12-3"),
        ("(2-4)", "(2-4)"),
        ("$1.5-2", "$1.5-2"),
        ("2-3E4", "2-3E4"),
        ("12-3AM", "12-3AM"),
        ("2026-001-", "2026-001-"),
        ("50%", "50%"),
        ("50%", "unrelated"),
        ("2.5%", "2.5%"),
        ("2.5%", "unrelated"),
        ("2026-12-27T09:00", "2026-12-27T09:00"),
        ("2026-12-27T09:00", "unrelated"),
        ("2026-12-27T99:99", "2026-12-27T99:99"),
        ("1-2-3", "unrelated"),
        ("99-99-99", " 99-99-99"),
    ],
)
def test_no_silent_wrong_sum_for_numeric_looking_label(
    tmp_path: Path, operation: str, label: str, cell_label: str
) -> None:
    path = tmp_path / "mixed.xlsx"
    book = Workbook()
    for row in [(cell_label, 1), (1002, 2 if operation == "write" else 3), ("Keep", 4), (1004, 10)]:
        book.active.append(row)
    book.active["C1"] = "<>" + label
    book.active["E1"] = "=SUMIF(A1:A4,C1,B1:B4)"
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    expected = sum(
        v
        for k, v in zip([cell_label, 1002, "Keep", 1004], [1, 3, 4, 10], strict=True)
        if k != label
    )
    refused, total = _verified_or_untouched(path, operation)
    assert refused or total == expected


@pytest.mark.parametrize("operation", ["write", "recalculate", "candidate"])
@pytest.mark.parametrize("criterion", ["27/12/2026", "27.12.2026", "27-12-2026"])
@pytest.mark.parametrize("via_cell", [False, True])
def test_localized_date_exclusion_never_saves_zero(
    tmp_path: Path, operation: str, criterion: str, via_cell: bool
) -> None:
    path = tmp_path / "days.xlsx"
    book = Workbook()
    for day, value in zip(range(27, 31), [1, 2 if operation == "write" else 3, 4, 10], strict=True):
        book.active.append([date(2026, 12, day), value])
    book.active["C1"] = criterion
    arg = '"<>"&C1' if via_cell else f'"<>{criterion}"'
    book.active["E1"] = f"=SUMIF(A1:A4,{arg},B1:B4)"
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    # If recognised as Dec 27, exclude one; if treated as text, exclude none.
    refused, total = _verified_or_untouched(path, operation)
    assert refused or total in {17, 18}


def _verified_or_untouched(path: Path, operation: str) -> tuple[bool, Any]:
    """Return a verified refusal or the computed total, leaving the expected value to each test."""
    before = path.read_bytes()
    if operation == "candidate":
        from coscribe.tools.office.xlsx.calc import recalculate

        copy = path.with_name("candidate.xlsx")
        copy.write_bytes(before)
        report = recalculate(copy, original=path)
        if missing := report.get("unchecked"):
            assert {"Sheet!E1", "Sheet!F1"} <= set(missing["cells"])
            assert path.read_bytes() == before
            return True, None
        saved = load_workbook(copy, data_only=True).active
        assert saved["F1"].value == 2 * saved["E1"].value
        assert path.read_bytes() == before
        return False, saved["E1"].value
    registered = {t.__name__: t for t in build_spreadsheet_tools(path.parent)}
    registered["ReadSpreadsheet"](path=path.name, sheet="Sheet", cell_range="A1:F4")
    try:
        if operation == "write":
            _write(path, "Sheet", "B2", [3])
        else:
            registered["RecalculateSpreadsheet"](path=path.name)
    except ValueError as exc:
        assert "unverified" in str(exc) and "Sheet!E1" in str(exc)
        assert path.read_bytes() == before
        return True, None
    saved = load_workbook(path, data_only=True).active
    assert saved["F1"].value == 2 * saved["E1"].value
    return False, saved["E1"].value


def test_calendar_and_identifier_controls_still_recalculate(tmp_path: Path) -> None:
    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "controls.xlsx"
    book = Workbook()
    sheet = book.active
    for label, numeric, day, amount in zip(
        ["2026-001", 1002, "Keep", 1004],
        [1, 2, 3, 4],
        range(27, 31),
        [1, 3, 4, 10],
        strict=True,
    ):
        sheet.append([label, numeric, date(2026, 12, day), amount])
    for col, criterion, column in [
        ("E", "2026-001", "A"),
        ("F", "2.0", "B"),
        ("G", "12/27/2026", "C"),
        ("H", "2026-12-27", "C"),
    ]:
        sheet[f"{col}1"] = f'=SUMIF({column}1:{column}4,"<>{criterion}",D1:D4)'
    book.save(path)
    result = recalculate(path)
    assert not result.get("unchecked")
    saved = load_workbook(path, data_only=True).active
    assert [saved[f"{col}1"].value for col in "EFGH"] == [17, 15, 17, 17]


@pytest.mark.parametrize("operation", ["write", "recalculate", "candidate"])
@pytest.mark.parametrize(
    ("criterion", "value"),
    [
        ("50%", 0.5),
        ("2.5%", 0.025),
        ("2026-12-27T09:00", datetime(2026, 12, 27, 9)),
        ("12/27/2026 9:00 AM", datetime(2026, 12, 27, 9)),
        ("2026-12-27T09:00:00Z", datetime(2026, 12, 27, 9)),
    ],
)
def test_percentage_and_timestamp_criteria_are_not_guessed(
    tmp_path: Path, operation: str, criterion: str, value: Any
) -> None:
    path = tmp_path / "values.xlsx"
    book = Workbook()
    for cell, amount in [(value, 1), (1, 2 if operation == "write" else 3), (2, 4), (3, 10)]:
        book.active.append([cell, amount])
    book.active["C1"] = criterion
    book.active["E1"] = '=SUMIF(A1:A4,"<>"&C1,B1:B4)'
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    refused, total = _verified_or_untouched(path, operation)
    assert refused or total in ({17, 18} if isinstance(value, datetime) else {17})


@pytest.mark.parametrize(
    "criterion", ["50%", "2.5%", "2026-12-27T09:00", "2026-12-27T99:99", "27/12/2026"]
)
def test_uncertain_punctuation_protects_all_conditional_aggregates(
    tmp_path: Path, criterion: str
) -> None:
    path = tmp_path / "totals.xlsx"
    book = Workbook()
    for row in [(criterion, 1), (12349, 3), ("OTHER", 4), (526, 10)]:
        book.active.append(row)
    c = '"<>' + criterion + '"'
    formulas = [
        f"=SUMIF(A1:A4,{c},B1:B4)",
        f"=SUMIFS(B1:B4,A1:A4,{c})",
        f"=AVERAGEIF(A1:A4,{c},B1:B4)",
        f"=AVERAGEIFS(B1:B4,A1:A4,{c})",
        f"=COUNTIF(A1:A4,{c})",
        f"=COUNTIFS(A1:A4,{c})",
        f"=_xlfn.MAXIFS(B1:B4,A1:A4,{c})",
        f"=_xlfn.MINIFS(B1:B4,A1:A4,{c})",
        "=IFERROR(SUM(E1:E8),0)",
    ]
    for i, formula in enumerate(formulas, 1):
        book.active[f"E{i}"] = formula
    book.save(path)
    before = path.read_bytes()
    registered = {t.__name__: t for t in build_spreadsheet_tools(path.parent)}
    with pytest.raises(ValueError, match="unverified") as exc:
        registered["RecalculateSpreadsheet"](path=path.name)
    assert all(f"Sheet!E{i}" in str(exc.value) for i in range(1, 10))
    assert path.read_bytes() == before


@pytest.mark.parametrize("operation", ["write", "recalculate", "candidate"])
@pytest.mark.parametrize(
    ("value", "operand"),
    [
        (2.5, " 2.5"),
        (2.5, "2.5 "),
        (2.5, " 2.5 "),
        (2, " 2"),
        (2, "2 "),
        (-2.5, " -2.5"),
        (2.5, " 2.5E0"),
        (2.5, "\t2.5"),
    ],
)
def test_padded_numeric_exclusions_never_publish_wrong_totals(
    tmp_path: Path, operation: str, value: float, operand: str
) -> None:
    path = tmp_path / "numbers.xlsx"
    book = Workbook()
    for row in [(value, 1), (1, 2 if operation == "write" else 3), (4, 4), (5, 10)]:
        book.active.append(row)
    book.active["C1"] = operand
    book.active["E1"] = '=SUMIF(A1:A4,"<>"&C1,B1:B4)'
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    refused, total = _verified_or_untouched(path, operation)
    assert refused or total == 17


@pytest.mark.parametrize(
    ("value", "operand"),
    [(2.5, "2.5"), (2, "2"), (-2.5, "-2.5"), (2.5, "2.5E0"), (" other ", " other ")],
)
def test_unpadded_numeric_and_padded_text_exclusions_still_compute(
    tmp_path: Path, value: Any, operand: str
) -> None:
    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "controls.xlsx"
    book = Workbook()
    for row in [(value, 1), (1, 3), (4, 4), (5, 10)]:
        book.active.append(row)
    book.active["C1"] = operand
    book.active["E1"] = '=SUMIF(A1:A4,"<>"&C1,B1:B4)'
    book.active["F1"] = '=AVERAGEIF(A1:A4,"<>"&C1,B1:B4)'
    book.active["G1"] = '=COUNTIF(A1:A4,"<>"&C1)'
    book.save(path)
    result = recalculate(path)
    assert not result.get("unchecked")
    saved = load_workbook(path, data_only=True).active
    assert saved["E1"].value == 17
    assert saved["F1"].value == pytest.approx(17 / 3)
    assert saved["G1"].value == 3


@pytest.mark.parametrize("operation", ["write", "recalculate", "candidate"])
@pytest.mark.parametrize("operand", [" 2.5", "2.5 "])
def test_padded_numeric_label_and_matching_number_are_ambiguous(
    tmp_path: Path, operation: str, operand: str
) -> None:
    path = tmp_path / "mixed.xlsx"
    book = Workbook()
    for row in [(operand, 1), (2.5, 2 if operation == "write" else 3), (4, 4), (5, 10)]:
        book.active.append(row)
    book.active["C1"] = operand
    book.active["E1"] = '=SUMIF(A1:A4,"<>"&C1,B1:B4)'
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    # Text-only exclusion yields 17; LibreOffice excludes both matching
    # values and yields 14. Do not guess the user's numeric interpretation.
    refused, _ = _verified_or_untouched(path, operation)
    assert refused


@pytest.mark.parametrize("operation", ["write", "recalculate", "candidate"])
@pytest.mark.parametrize(
    ("formula", "before_value", "after_value"),
    [
        ('AVERAGE(IF(A1:A4<>"Skip",B1:B4))', 16 / 3, 17 / 3),
        ('AVERAGE(IF(A1:A4="Keep",B1:B4))', 4, 4),
        ('MEDIAN(IF(A1:A4="Keep",B1:B4))', 4, 4),
        ('COUNT(IF(A1:A4<>"Skip",B1:B4))', 3, 3),
        ('AVERAGE(IF(A1:A4<>"Skip",B1:B4,FALSE))', 4, 4.25),
        ('MEDIAN(IF(A1:A4="Skip",FALSE,B1:B4))', 3, 3.5),
        ('COUNT(IF(A1:A4<>"Skip",B1:B4,0))', 4, 4),
        ('COUNT(IF(A1:A4<>"Skip",B1:B4,""))', 3, 3),
        ('IFERROR(AVERAGE(IF(A1:A4<>"Skip",B1:B4)),0)*2', 32 / 3, 34 / 3),
    ],
)
def test_array_if_aggregate_does_not_publish_wrong_cache(
    tmp_path: Path, operation: str, formula: str, before_value: float, after_value: float
) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    path = tmp_path / "array.xlsx"
    book = Workbook()
    for row in [("Skip", 1), (7, 2 if operation == "write" else 3), ("Keep", 4), (8, 10)]:
        book.active.append(row)
    book.active["E1"] = ArrayFormula("E1", "=" + formula)
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    if operation == "write":
        # Independently seeded correct pre-edit numeric caches. The affected
        # edit must not quietly replace them with an incorrect number.
        _seed(path, {"E1": ("n", str(before_value)), "F1": ("n", str(2 * before_value))})
    refused, total = _verified_or_untouched(path, operation)
    assert refused or total == pytest.approx(after_value)


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ('SUM(IF(A1:A4<>"Skip",B1:B4))', 17),
        ('MIN(IF(A1:A4<>"Skip",B1:B4))', 3),
        ('MAX(IF(A1:A4<>"Skip",B1:B4))', 10),
        ('SMALL(IF(A1:A4<>"Skip",B1:B4),1)', 3),
        ('STDEV(IF(A1:A4<>"Skip",B1:B4))', 3.785938897200183),
        ("AVERAGE(B1:B4)", 4.5),
        ("MEDIAN(B1:B4)", 3.5),
        ("COUNT(B1:B4)", 4),
        ('AVERAGE(IF(A1="Skip",B1))', 1),
        ('IF(A1="Skip",AVERAGE(B1:B4),0)', 4.5),
    ],
)
def test_other_array_aggregates_and_scalar_if_still_calculate(
    tmp_path: Path, formula: str, expected: float
) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "control.xlsx"
    book = Workbook()
    for row in [("Skip", 1), (7, 3), ("Keep", 4), (8, 10)]:
        book.active.append(row)
    book.active["E1"] = ArrayFormula("E1", "=" + formula)
    book.save(path)
    report = recalculate(path)
    assert not report.get("unchecked")
    assert load_workbook(path, data_only=True).active["E1"].value == pytest.approx(expected)


@pytest.mark.parametrize(
    ("formula", "array_ref"),
    [
        ('COUNT(IF(Flags<>"Skip",Amounts))', "E1"),
        ('MEDIAN(IF(Flags="Keep",Amounts))', "E1:E1"),
        ("COUNT(IF({TRUE,FALSE,TRUE,FALSE},{1,2,3,4}))", "E1"),
        ('AVERAGE(IFERROR(IF(A1:A4<>"Skip",B1:B4),0))', "E1"),
    ],
)
def test_array_if_uncertainty_covers_named_ranges_and_nested_arguments(
    tmp_path: Path, formula: str, array_ref: str
) -> None:
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.formula import ArrayFormula

    path = tmp_path / "named.xlsx"
    book = Workbook()
    for row in [("Skip", 1), (7, 3), ("Keep", 4), (8, 10)]:
        book.active.append(row)
    book.defined_names.add(DefinedName("Flags", attr_text="Sheet!$A$1:$A$4"))
    book.defined_names.add(DefinedName("Amounts", attr_text="Sheet!$B$1:$B$4"))
    book.active["E1"] = ArrayFormula(array_ref, "=" + formula)
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    refused, _ = _verified_or_untouched(path, "recalculate")
    assert refused


def test_quoted_and_sibling_if_do_not_hide_verified_array_total(tmp_path: Path) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "control.xlsx"
    book = Workbook()
    for row in [("Skip", 1), (7, 3), ("Keep", 4), (8, 10)]:
        book.active.append(row)
    book.active["E1"] = ArrayFormula("E1", '=AVERAGE(B1:B4)+IF(A1="Skip",1,0)')
    book.active["E2"] = ArrayFormula("E2", '=AVERAGE(B1:B4)&"IF("')
    book.save(path)
    report = recalculate(path)
    assert not report.get("unchecked")
    saved = load_workbook(path, data_only=True).active
    assert saved["E1"].value == 5.5
    assert saved["E2"].value == "4.5IF("


def test_recalculate_does_not_certify_wrong_array_cache(tmp_path: Path) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    path = tmp_path / "previously-wrong.xlsx"
    book = Workbook()
    for row in [("Skip", 1), (7, 3), ("Keep", 4), (8, 10)]:
        book.active.append(row)
    book.active["E1"] = ArrayFormula("E1", '=AVERAGE(IF(A1:A4<>"Skip",B1:B4))')
    book.active["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    _seed(path, {"E1": ("n", "4.25"), "F1": ("n", "8.5")})
    before = path.read_bytes()
    registered = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    with pytest.raises(ValueError, match="unverified") as exc:
        registered["RecalculateSpreadsheet"](path=path.name)
    assert all(f"Sheet!{address}" in str(exc.value) for address in ("E1", "F1"))
    assert path.read_bytes() == before


@pytest.mark.parametrize("operation", ["write", "recalculate", "candidate"])
@pytest.mark.parametrize("scope", ["whole", "table", "table#Data"])
@pytest.mark.parametrize("mixed", [False, True])
def test_whole_column_and_table_exclusions_verify_the_same_totals(
    tmp_path: Path, operation: str, scope: str, mixed: bool
) -> None:
    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "ledger.xlsx"
    book = Workbook()
    data = book.active
    data.append(["Status", "Amount"])
    for row in [
        ("Open", 1),
        ("Cancelled", 2),
        (7 if mixed else "Paid", 4 if operation == "write" else 5),
        (None if mixed else "Open", 10),
    ]:
        data.append(row)
    if scope.startswith("table"):
        # Deliberately different from every legitimate amount. The table
        # data selector must not include the totals row.
        data.append(["Totals", 1000])
        data.add_table(
            Table(displayName="Orders", ref="A1:B6", totalsRowCount=1, totalsRowShown=True)
        )
        status, amount = (
            ("Orders[Status]", "Orders[Amount]")
            if scope == "table"
            else ("Orders[[#Data],[Status]]", "Orders[[#Data],[Amount]]")
        )
    else:
        status, amount = "$A:$A", "$B:$B"
    formulas = [
        f'=SUMIFS({amount},{status},"<>Cancelled")',
        f'=AVERAGEIFS({amount},{status},"<>Cancelled")',
        f'=_xlfn.MAXIFS({amount},{status},"<>Cancelled")',
        f'=_xlfn.MINIFS({amount},{status},"<>Cancelled")',
        f'=SUMIF({status},"<>Cancelled",{amount})',
        f'=AVERAGEIF({status},"<>Cancelled",{amount})',
        "=IFERROR(E1,0)*2",
    ]
    expected = [16, 16 / 3, 10, 1, 16, 16 / 3, 32]
    if scope.startswith("table"):
        formulas.extend([f'=COUNTIFS({status},"<>Cancelled")', f'=COUNTIF({status},"<>Cancelled")'])
        expected.extend([3, 3])
    for index, formula in enumerate(formulas, 1):
        data[f"E{index}"] = formula
    book.save(path)
    if operation == "candidate":
        result = recalculate(path)
    else:
        tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
        tools["ReadSpreadsheet"](path=path.name, sheet="Sheet", cell_range="A1:E7")
        if operation == "write":
            result = _write(path, "Sheet", "B4", [5])["recalc"]
        else:
            result = tools["RecalculateSpreadsheet"](path=path.name)
    assert not result.get("unchecked")
    assert [
        c.value for c in load_workbook(path, data_only=True).active["E"][: len(expected)]
    ] == pytest.approx(expected)
    assert [c.value for c in load_workbook(path).active["E"][: len(formulas)]] == formulas


def test_whole_column_uses_all_amount_rows_across_sheets(tmp_path: Path) -> None:
    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "cross-sheet.xlsx"
    book = Workbook()
    book.active.title = "Data Sheet"
    book.active["A2"], book.active["A3"] = "Open", "Cancelled"
    amounts = book.create_sheet("Amounts")
    amounts["B2"], amounts["B3"], amounts["B8"] = -2, -3, -5
    # A formatted but empty distant row is not an amount.
    amounts["B200000"].number_format = "0.00"
    summary = book.create_sheet("Summary")
    summary["E1"] = "=SUMIFS(Amounts!B:B,'Data Sheet'!A:A,\"<>Cancelled\")"
    summary["E2"] = "=_xlfn.MAXIFS(Amounts!B:B,'Data Sheet'!A:A,\"<>Cancelled\")"
    summary["E3"] = "=AVERAGEIFS(Amounts!B:B,'Data Sheet'!A:A,\"<>Cancelled\")"
    book.save(path)
    report = recalculate(path)
    assert not report.get("unchecked")
    saved = load_workbook(path, data_only=True)["Summary"]
    assert [saved[f"E{i}"].value for i in (1, 2, 3)] == [-7, -2, -3.5]


def test_whole_column_dependency_includes_new_rows_after_a_verified_save(tmp_path: Path) -> None:
    path = tmp_path / "growing.xlsx"
    book = Workbook()
    book.active.append(["Status", "Amount"])
    book.active.append(["Open", 5])
    formula = '=SUMIFS(B:B,A:A,"<>Cancelled")'
    book.active["E1"] = formula
    book.active["F1"] = "=E1*2"
    book.save(path)
    tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    tools["RecalculateSpreadsheet"](path=path.name)
    assert load_workbook(path, data_only=True).active["E1"].value == 5
    _write(path, "Sheet", "B10", [7])
    saved = load_workbook(path, data_only=True).active
    assert (saved["E1"].value, saved["F1"].value) == (12, 24)
    assert load_workbook(path).active["E1"].value == formula


def test_nonidentical_extended_ranges_keep_excel_shape_error(tmp_path: Path) -> None:
    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "shapes.xlsx"
    book = Workbook()
    sheet = book.active
    for row in [
        ("Status", "Amount", "Status", "Amount"),
        ("Open", 1, "Open", 1),
        ("Cancelled", 2, "Cancelled", 2),
        ("Paid", 3, None, None),
    ]:
        sheet.append(row)
    sheet.add_table(Table(displayName="LongTable", ref="A1:B4"))
    sheet.add_table(Table(displayName="ShortTable", ref="C1:D3"))
    sheet["E1"] = '=SUMIFS(LongTable[Amount],ShortTable[Status],"<>Cancelled")'
    sheet["E2"] = '=SUMIFS(B:B,A2:A4,"<>Cancelled")'
    book.save(path)
    report = recalculate(path)
    assert not report.get("unchecked")
    saved = load_workbook(path, data_only=True).active
    assert [saved["E1"].value, saved["E2"].value] == ["#VALUE!", "#VALUE!"]


@pytest.mark.parametrize("case", ["count", "countifs", "large", "array", "unknown_table"])
def test_unprovable_whole_column_or_table_still_refuses_safely(tmp_path: Path, case: str) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    path = tmp_path / "unsafe.xlsx"
    book = Workbook()
    sheet = book.active
    for row in [("Status", "Amount"), ("Open", 1), ("Cancelled", 2), (7, 3)]:
        sheet.append(row)
    if case in ("count", "countifs"):
        function = "COUNTIF" if case == "count" else "COUNTIFS"
        formula = f'={function}(A:A,"<>Cancelled")'
    elif case == "unknown_table":
        sheet.add_table(Table(displayName="Orders", ref="A1:B4"))
        formula = '=SUMIFS(Orders[[#All],[Amount]],Orders[[#All],[Status]],"<>Cancelled")'
    else:
        formula = '=SUMIFS(B:B,A:A,"<>Cancelled")'
        if case == "large":
            sheet["B100001"] = 9
        elif case == "array":
            sheet["C1"] = ArrayFormula("C1:C4", "=B1:B4*2")
    sheet["E1"] = formula
    sheet["F1"] = "=IFERROR(E1,0)*2"
    book.save(path)
    before = path.read_bytes()
    tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    with pytest.raises(ValueError, match="unverified") as exc:
        tools["RecalculateSpreadsheet"](path=path.name)
    assert all(f"Sheet!{address}" in str(exc.value) for address in ("E1", "F1"))
    assert path.read_bytes() == before


def test_whole_column_aggregate_uses_a_second_numeric_predicate(tmp_path: Path) -> None:
    from coscribe.tools.office.xlsx.calc import recalculate

    path = tmp_path / "filtered.xlsx"
    book = Workbook()
    for row in [
        ("Status", "Amount", "Level"),
        ("Cancelled", 2, 8),
        ("Open", 3, 1),
        (7, 4, 2),
        (None, 5, 3),
    ]:
        book.active.append(row)
    book.active["E1"] = '=SUMIFS(B:B,A:A,"<>Cancelled",C:C,">=2")'
    book.active["E2"] = '=_xlfn.MAXIFS(B:B,A:A,"<>Cancelled",C:C,">=2")'
    book.save(path)
    result = recalculate(path)
    assert not result.get("unchecked")
    saved = load_workbook(path, data_only=True).active
    assert [saved["E1"].value, saved["E2"].value] == [9, 5]


@pytest.mark.parametrize("scope", ["whole", "table"])
@pytest.mark.parametrize(("criterion", "value"), [("1,234", 1234), ("-1,234.5", -1234.5)])
def test_existing_ambiguous_grouped_number_refusal_is_preserved(
    tmp_path: Path, scope: str, criterion: str, value: float
) -> None:
    path = tmp_path / "grouped.xlsx"
    book = Workbook()
    for row in [("Status", "Amount"), (value, 1), ("Open", 3), (7, 4)]:
        book.active.append(row)
    if scope == "table":
        book.active.add_table(Table(displayName="Orders", ref="A1:B4"))
        status, amount = "Orders[Status]", "Orders[Amount]"
    else:
        status, amount = "A:A", "B:B"
    book.active["E1"] = f'=SUMIFS({amount},{status},"<>{criterion}")'
    book.active["F1"] = "=E1*2"
    book.save(path)
    refused, _ = _verified_or_untouched(path, "recalculate")
    assert refused
