"""Range boundaries and missing rows in streaming XLSX reads."""

from datetime import date
from io import BytesIO

import pytest
from coscribe_xlsx import SheetReadError, read_sheet
from openpyxl import Workbook


def test_blanks_dates_and_literals_in_a_sparse_range() -> None:
    book = Workbook()
    sales = book.create_sheet("Sales")
    sales["C2"] = date(2026, 12, 19)
    sales["B2"] = False
    sales["D2"] = "Monthly"
    stream = BytesIO()
    book.save(stream)
    cells = read_sheet(stream.getvalue(), "Sales", "$B$2:D3").cells
    assert [(cell.address, cell.value) for cell in cells] == [
        ("B2", False),
        ("C2", "2026-12-19T00:00:00"),
        ("D2", "Monthly"),
        ("B3", None),
        ("C3", None),
        ("D3", None),
    ]


@pytest.mark.parametrize("area", ["B:A", "B2:A1", "XFE1", "A1048577", "A1:A1001", "A1,B2", "2:5"])
def test_invalid_ranges_are_rejected_before_opening_the_workbook(area: str) -> None:
    with pytest.raises(SheetReadError):
        read_sheet(b"", "Sales", area)
