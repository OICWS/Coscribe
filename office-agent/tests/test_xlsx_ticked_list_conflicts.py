"""An output range mentioned in a note or formula doesn't make that cell part of the list."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx.build import modify_workbook
from coscribe.tools.office.xlsx.form_controls import plan


def _fixture() -> tuple[Workbook, dict[str, Any]]:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Tags"
    sheet["B2"], sheet["B3"] = "North", "South"
    sheet["A2"], sheet["A3"] = "A", "B"
    book.create_sheet("Summary")
    return book, {"op": "checkboxes", "sheet": "Tags", "range": "B2:B3", "link": "P2", "list": "I2"}


@pytest.mark.parametrize(
    "old", ["Review $Q$2:$Q$3 before use", "=SUM($Q$2:$Q$3)", "Unrelated note"]
)
def test_writing_a_ticked_list_refuses_unrelated_output_content(tmp_path: Path, old: str) -> None:
    book, op = _fixture()
    path = tmp_path / "report.xlsx"
    book["Tags"]["I3"] = old
    book.save(path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="the list would write over I3"):
        modify_workbook(path, [op])
    assert path.read_bytes() == original


@pytest.mark.parametrize("grouped", [False, True])
def test_same_list_may_be_repeated_but_an_altered_row_is_not_its_formula(grouped: bool) -> None:
    book, op = _fixture()
    op["list"] = "Summary!C5"
    if grouped:
        op["list_with"] = "A"
    sheet = book["Summary"]
    plan(book, op)
    column = "D" if grouped else "C"
    old = sheet[f"{column}6"].value
    assert isinstance(old, str) and old.startswith("=IFERROR(")
    original = [cell.value for row in sheet["C5:D6"] for cell in row]
    plan(book, op)
    assert [cell.value for row in sheet["C5:D6"] for cell in row] == original
    # Another generated row also mentions the count range, but not for this cell.
    sheet[f"{column}6"].value = sheet[f"{column}5"].value
    with pytest.raises(ValueError, match=f"the list would write over {column}6"):
        plan(book, op)
    assert sheet[f"{column}6"].value != old
