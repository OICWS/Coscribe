"""Workbook formats in the read-only Excel preview."""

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


def test_explicit_date_locales_in_attachment_preview(tmp_path: Path) -> None:
    path = tmp_path / "regional-format-controls.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Sales review"
    for row, fmt in enumerate(
        [
            "[$-040C]dddd d mmmm yyyy",
            '[$-0804]dddd yyyy"年"m"月"d"日"',
            "yyyy-mm-dd",
            "General",
            'yyyy";literal dddd;"mm-dd',
            '"[$-040C]"dddd mmmm',
            "dddd mmmm;[$-040C]dddd mmmm",
        ],
        4,
    ):
        sheet.cell(row, 2, 46210).number_format = fmt
    sheet["B11"] = 1.128472222222222
    sheet["B11"].number_format = "[h]:mm"
    sheet["B12"] = 46024
    sheet["B12"].number_format = "[$-040c]dddd d mmmm yyyy"
    book.save(path)
    original = path.read_bytes()

    cells = read_spreadsheet(path, None)["sheet"]["cells"]
    assert {row: shown for row, _, shown, *_ in cells} == {
        4: "mardi 7 juillet 2026",
        5: "星期二 2026年7月7日",
        6: "2026-07-07",
        7: "46210",
        8: "2026;literal dddd;07-07",
        9: "[$-040C]Tuesday July",
        10: "Tuesday July",
        11: "27:05",
        12: "vendredi 2 janvier 2026",
    }
    assert path.read_bytes() == original
