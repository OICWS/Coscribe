"""Formula values computed in-process (decision 0012), written into the file's cells."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook, load_workbook

from coscribe import state_files
from coscribe.tools.office.xlsx.calc import recalculate


def test_values_land_on_the_right_sheet_whatever_its_name_or_order(tmp_path: Path) -> None:
    path = tmp_path / "b.xlsx"
    book = Workbook()
    book.active.title = "汇总"
    book["汇总"]["A1"] = "='数据 1'!A1*2"
    book.create_sheet("数据 1")["A1"] = 21
    book.move_sheet("数据 1", offset=-1)
    book.save(path)

    report = recalculate(path)

    assert report["status"] == "success" and report["total_formulas"] == 1
    assert load_workbook(path, data_only=True)["汇总"]["A1"].value == 42


def test_errors_are_counted_by_code_and_stored_as_errors(tmp_path: Path) -> None:
    path = tmp_path / "b.xlsx"
    book = Workbook()
    book.active.append(["=1/0", "=1/0", "=NA()", "=1+1"])
    book.save(path)

    report = recalculate(path)

    assert report["status"] == "errors_found" and report["total_errors"] == 3
    assert report["error_locations"] == {"#DIV/0!": ["Sheet!A1", "Sheet!B1"], "#N/A": ["Sheet!C1"]}
    with zipfile.ZipFile(path) as archive:
        assert b'<c r="A1" t="e"><f>1/0</f><v>#DIV/0!</v>' in archive.read(
            "xl/worksheets/sheet1.xml"
        )


def test_a_recalculated_value_replaces_a_stale_one(tmp_path: Path) -> None:
    path = tmp_path / "b.xlsx"
    book = Workbook()
    book.active.append([5, "=A1>3"])
    book.save(path)
    recalculate(path)
    book = load_workbook(path)
    book.active["A1"] = 1
    book.save(path)

    recalculate(path)

    assert load_workbook(path, data_only=True).active["B1"].value is False


def test_a_file_the_engine_cannot_read_is_skipped_untouched(tmp_path: Path) -> None:
    path = tmp_path / "b.xlsx"
    path.write_bytes(b"not a workbook")

    report = recalculate(path)

    assert report["status"] == "skipped" and report["skipped_reason"]
    assert path.read_bytes() == b"not a workbook"


def test_recalculation_leaves_a_formula_free_workbook_untouched(tmp_path: Path) -> None:
    path = tmp_path / "plain.xlsx"
    book = Workbook()
    book.active.append(["name", 1])
    book.save(path)
    os.utime(path, (1_600_000_000, 1_600_000_000))
    before = path.stat()
    contents = path.read_bytes()

    report = recalculate(path)

    assert report["status"] == "success" and report["total_formulas"] == 0
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    assert path.read_bytes() == contents


def test_recalculation_retries_a_transient_windows_replace_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "formula.xlsx"
    book = Workbook()
    book.active.append(["=1+1"])
    book.save(path)
    real_replace = state_files.os.replace
    attempts: list[Path] = []

    def replace(src: Path, target: Path) -> None:
        attempts.append(src)
        if len(attempts) == 1:
            raise PermissionError("File temporarily in use")
        real_replace(src, target)

    monkeypatch.setattr(state_files, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(state_files, "os", SimpleNamespace(replace=replace))

    assert recalculate(path)["status"] == "success"
    assert len(attempts) == 2
    assert load_workbook(path, data_only=True).active["A1"].value == 2
    assert list(tmp_path.iterdir()) == [path]


def test_a_function_the_engine_lacks_is_not_checked_rather_than_an_error(tmp_path: Path) -> None:
    path = tmp_path / "b.xlsx"
    book = Workbook()
    book.active.append(['=CUBEVALUE("x")', "=A1+1", "=NOSUCHFN(1)", "=Totl*2", "=1+1"])
    book.save(path)

    report = recalculate(path)

    assert report["unchecked"]["cells"] == ["Sheet!A1", "Sheet!B1"]
    assert report["error_locations"] == {"#NAME?": ["Sheet!C1", "Sheet!D1"]}
    assert load_workbook(path, data_only=True).active["E1"].value == 2


def test_a_defined_name_is_a_name_excel_knows(tmp_path: Path) -> None:
    from openpyxl.workbook.defined_name import DefinedName

    path = tmp_path / "b.xlsx"
    book = Workbook()
    book.active.append([3, '=Rate*CUBEVALUE("x")'])
    book.defined_names["Rate"] = DefinedName("Rate", attr_text="Sheet!$A$1")
    book.save(path)

    assert recalculate(path)["unchecked"]["cells"] == ["Sheet!B1"]


def test_a_result_is_worked_out_from_shown_texts_and_stored_with_its_escapes(
    tmp_path: Path,
) -> None:
    path = tmp_path / "escapes.xlsx"
    book = Workbook()
    sheet = book.active
    for row, text in enumerate(["_x005F_x0041_", "a_x000D_b", "a_x0001_&b", "Box005F_R12"], 1):
        sheet.cell(row, 1, text)
        sheet.cell(row, 2, f"=A{row}")
        sheet.cell(row, 3, f"=LEN(A{row})")
    sheet["D1"] = '="_x0041_"'
    book.save(path)

    assert recalculate(path)["status"] == "success"

    values = load_workbook(path, data_only=True).active
    assert [values.cell(row, 2).value for row in range(1, 5)] == [
        values.cell(row, 1).value for row in range(1, 5)
    ]
    assert [values.cell(row, 3).value for row in range(1, 5)] == [7, 3, 4, 11]
    assert values["D1"].value == "_x005F_x0041_"
    assert load_workbook(path).active["D1"].value == '="_x0041_"'
