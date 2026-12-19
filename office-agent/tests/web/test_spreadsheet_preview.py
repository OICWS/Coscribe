"""Elapsed hours and time of day share a serial value but use different clocks."""

from pathlib import Path

from openpyxl import Workbook

from coscribe.web.spreadsheet_preview import read_spreadsheet


def test_elapsed_hours_in_grid_and_selected_value(tmp_path: Path) -> None:
    path = tmp_path / "regional-format-controls.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales review"
    duration = 1.128472222222222
    for row, (value, fmt) in enumerate(
        [
            (duration, "h:mm"),
            (duration, "General"),
            (46024, "yyyy-mm-dd"),
            (0.125, "0.0%"),
            (duration, "[h]:mm"),
            (2.5, r"[h]\:mm"),
            (0, "[h]:mm"),
            (1 - 20 / 86400, "[H]:mm"),
            (duration, "[h]:mm:ss"),
        ],
        7,
    ):
        sheet.cell(row, 2, value).number_format = fmt
    book.save(path)
    original = path.read_bytes()

    cells = read_spreadsheet(path, None)["sheet"]["cells"]
    values = {row: (shown, selected) for row, _, shown, selected, *_ in cells}
    assert values[11] == ("27:05", "27:05")
    assert values[12] == ("60:00", "60:00")
    assert values[13] == ("0:00", "0:00")
    assert values[14] == ("24:00", "24:00")
    assert values[15] == ("1 day, 3:05:00", "1 day, 3:05:00")
    assert values[7] == ("3:05", "1900-01-01 03:05:00")
    assert values[8] == ("1.128472222", str(duration))
    assert values[9][0] == "2026-01-02"
    assert values[10] == ("12.5%", "0.125")
    assert path.read_bytes() == original
