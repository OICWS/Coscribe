"""Regression cases for the Excel verifier in #1549 stage 5a."""

from datetime import date
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904
from openpyxl.worksheet.table import Table

from coscribe.tools.office.xlsx import build_spreadsheet_tools, workbook_findings


def _seed(path: Path, *sheets: dict[str, int | str]) -> None:
    """Seed native formula caches independently of the calculator being tested."""
    with ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    for i, cells in enumerate(sheets, 1):
        part = f"xl/worksheets/sheet{i}.xml"
        root = etree.fromstring(parts[part])
        for address, value in cells.items():
            cell = root.find(f".//{{*}}c[@r='{address}']")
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


@pytest.mark.parametrize("headset", [False, True])
def test_unverified_table_totals_are_named_and_original_is_intact(
    tmp_path: Path, headset: bool
) -> None:
    path = tmp_path / "purchases.xlsx"
    _purchases(path, headset)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified") as refused:
        if headset:
            _write(path, "Requests", "C4", ["On Hold", 2])
        else:
            _write(path, "Requests", "B2", ["Tripod stand"])
    findings, incomplete = workbook_findings(path)
    for where in [
        "Requests!F2",
        "Requests!F5" if headset else "Requests!F4",
        "Summary!B2",
        "Summary!B3",
    ]:
        assert where in str(refused.value)
        assert where in incomplete["some formulas"]
    assert "Do not" in str(refused.value)
    assert not any("#ERROR!" in finding["problem"] for finding in findings)
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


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
    from coscribe.tools.office.xlsx.compare import snapshot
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
