"""After an edit the model is told to fix what the edit caused, not what the workbook had."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx.build import modify_workbook, write_cells


def _narrow(path: Path) -> Path:
    """Two layout problems of the user's own: `###` in B2 and cut-off text in A3."""
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "S"
    for row in (["Item", "Sum"], ["Rent", 123456789], ["A long label nobody widened", 5]):
        sheet.append(row)
    sheet["B4"] = "=B2*1"
    sheet.column_dimensions["A"].width = 10
    sheet.column_dimensions["B"].width = 5
    book.save(path)
    return path


def _write(path: Path, at: str, rows: list[list[Any]], **more: Any) -> dict[str, Any]:
    return write_cells(path, [{"sheet": "S", "at": at, "rows": rows}], **more)


def test_problems_the_workbook_had_are_named_but_not_given_to_fix(tmp_path: Path) -> None:
    report = _write(_narrow(tmp_path / "user.xlsx"), "D1", [["Note"]])

    assert report["findings"] == []
    # B4 has no saved result in the file: it is computed for the comparison.
    for cell in ("S!B2", "S!A3", "S!B4"):
        assert cell in report["older_problems"]
    assert "widen" not in report["older_problems"]


def test_a_problem_the_edit_causes_is_still_given_to_fix(tmp_path: Path) -> None:
    path = _narrow(tmp_path / "user.xlsx")

    narrowed = modify_workbook(path, [{"op": "cols", "sheet": "S", "cols": "B", "width": 3}])

    assert any(f.startswith("S!B2 prints as ###") for f in narrowed["findings"])  # made worse
    assert not any("A3" in f for f in narrowed["findings"])
    assert "S!A3" in narrowed["older_problems"]


def test_a_formula_result_the_edit_made_too_long_is_a_new_problem(tmp_path: Path) -> None:
    """The file has no saved result for B1, so the comparison must not borrow the new one."""
    path = tmp_path / "user.xlsx"
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "S"
    sheet.append(["ok", "=A1", "next"])
    sheet.column_dimensions["B"].width = 5
    book.save(path)

    report = _write(path, "A1", [["a much longer text than before"]], overwrite=True)

    assert any(f.startswith("S!B1 text is cut off") for f in report["findings"])
    assert "older_problems" not in report


def test_older_problems_are_known_on_a_renamed_sheet(tmp_path: Path) -> None:
    report = modify_workbook(
        _narrow(tmp_path / "user.xlsx"),
        [
            {"op": "rename_sheet", "sheet": "S", "name": "New"},
            {"op": "freeze", "sheet": "New", "at": "A2"},
        ],
    )

    assert report["findings"] == []
    assert "New!B2" in report["older_problems"]


def test_a_new_workbook_has_no_older_problems(tmp_path: Path) -> None:
    report = _write(tmp_path / "new.xlsx", "A1", [[1, "=A1*2"], [2, 4], [3, "=A3*2"]])

    assert report["findings"] == ["S!B2 is a typed number between formulas"]
    assert "older_problems" not in report


@pytest.mark.parametrize(("width", "fits"), [(2.996339, True), (2.5, False)])
def test_a_value_that_fits_its_column_is_not_reported(
    tmp_path: Path, width: float, fits: bool
) -> None:
    """Excel's own best fit for two digits is 2.71."""
    path = tmp_path / "fit.xlsx"
    write_cells(path, [{"sheet": "S", "rows": [["Age"], [30]]}])

    report = modify_workbook(path, [{"op": "cols", "sheet": "S", "cols": "A", "width": width}])

    assert (report["findings"] == []) is fits


def test_a_short_heading_in_a_default_column_is_not_called_cut_off(tmp_path: Path) -> None:
    path = tmp_path / "headings.xlsx"
    book = Workbook()
    book.active.title = "S"
    book.active.append(["Account", "Balance"])
    book.save(path)

    report = _write(path, "A3", [["x"]])

    assert report["findings"] == [] and "older_problems" not in report
    assert "A" not in load_workbook(path)["S"].column_dimensions
