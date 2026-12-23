"""Fractional seconds in the attachment grid are data, not literal trailing zeros."""

from datetime import datetime, time
from pathlib import Path

from openpyxl import Workbook

from coscribe.web.spreadsheet_preview import read_spreadsheet


def test_grid_keeps_milliseconds_and_does_not_invent_a_different_timestamp(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    samples = [
        (time(15, 4, 5, 123000), "hh:mm:ss.000", "15:04:05.123"),
        (time(15, 4, 5, 789000), "hh:mm:ss.000", "15:04:05.789"),
        (time(15, 4, 5, 786000), "h:mm:s.00", "15:04:5.79"),
        (time(11, 59, 59, 982000), "h:mm:ss.0 AM/PM", "11:59:59.982 AM"),
        (
            datetime(2026, 12, 31, 23, 59, 59, 977000),
            "yyyy-mm-dd hh:mm:ss.0",
            "2026-12-31 23:59:59.977",
        ),
        (time(15, 4, 5), "hh:mm:ss", "15:04:05"),
        (time(15, 4, 5, 789000), 'hh:mm:ss".000"', "15:04:05.000"),
        (time(15, 4, 5, 789000), r"hh:mm:ss\.\0\0", "15:04:05.00"),
        (time(15, 4, 5), "hh:mm:ss;hh:mm:ss.000", "15:04:05"),
    ]
    for row, (value, fmt, _) in enumerate(samples, 1):
        sheet.cell(row, 1, value).number_format = fmt
    path = tmp_path / "events.xlsx"
    book.save(path)
    original = path.read_bytes()
    cells = read_spreadsheet(path, None)["sheet"]["cells"]
    for row, _, shown, bar, *_ in cells:
        value, _, expected = samples[row - 1]
        assert shown == expected
        assert bar == str(value)
    assert path.read_bytes() == original
