"""One reading of number formats: what a cell shows in the preview, in a chat chart and in Excel."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx import displayed_text
from coscribe.tools.office.xlsx.chat_chart import read_chat_chart
from coscribe.web.spreadsheet_preview import read_spreadsheet

PASS = '[>=80]0" PASS";0" FAIL"'
FAIL = '[<80]0" FAIL";0" PASS"'
ACCOUNTING = r'_(* #,##0_);_(* \(#,##0\);_(* "-"_);_(@_)'
LOW_HIGH = '[>100]0" high";[<-100]0" low";0.0" mid"'


@pytest.mark.parametrize(
    ("value", "fmt", "shown"),
    [
        # Bug 255: the condition of a section chooses it, not the sign alone.
        (92, PASS, "92 PASS"),
        (65, PASS, "65 FAIL"),
        (80, PASS, "80 PASS"),
        (79, FAIL, "79 FAIL"),
        (80, FAIL, "80 PASS"),
        # A section that positive numbers reach too does not hide the minus sign.
        (-5, PASS, "-5 FAIL"),
        (-300, LOW_HIGH, "300 low"),
        (-2.5, LOW_HIGH, "-2.5 mid"),
        (101, LOW_HIGH, "101 high"),
        (60, "[>=80]0;[<50]0.0", "60"),
        # Bug 356: `_(` leaves a gap as wide as a parenthesis and prints none.
        (1250, ACCOUNTING, "1,250"),
        (-1250, ACCOUNTING, "(1,250)"),
        (0, ACCOUNTING, "-"),
        # Bug 282: a half rounds away from zero.
        (0.125, "0.00", "0.13"),
        (-0.125, "0.00", "-0.13"),
        (2.5, "0", "3"),
        (1.005, "0.00", "1.01"),
        (0.3425, "0.0%", "34.3%"),
        (12350, "0.00E+00", "1.24E+04"),
        (9.995, "0.00E+00", "1.00E+01"),
        # Bug 240: General writes what does not fit as a power of ten.
        (1234567890123, "General", "1.23457E+12"),
        (-1234567890123, "General", "-1.23457E+12"),
        (12345678901, "General", "12345678901"),
        (-12345678901, "General", "-12345678901"),
        (99999999999.9, "General", "1E+11"),
        (1234567.891234, "General", "1234567.891"),
        (0.1 + 0.2, "General", "0.3"),
        (0.0000123456, "General", "1.23456E-05"),
        (0.000016, "General", "0.000016"),
        (1e-12, "General", "1E-12"),
        (0, "General", "0"),
        # `#` prints no digit that says nothing.
        (1.5, "0.0##", "1.5"),
        (0, "#,###", ""),
        (0.5, "# ?/?", "0.5"),
    ],
)
def test_a_number_shows_as_it_does_in_excel(value: float, fmt: str, shown: str) -> None:
    assert displayed_text(value, fmt).strip() == shown


def _book(path: Path, fmt: str, values: list[object]) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Label", "Amount"])
    for row, value in enumerate(values, 2):
        sheet.cell(row, 1, value).number_format = fmt
        sheet.cell(row, 2, row)
    book.save(path)


@pytest.mark.parametrize(
    ("fmt", "values", "shown"),
    [
        (
            "yyyy-mm-dd",
            [dt.date(2026, 12, 1), dt.date(2026, 12, 2)],
            ["2026-12-01", "2026-12-02"],
        ),
        ("d mmm yy", [dt.datetime(2026, 3, 9, 8), dt.date(2027, 4, 10)], ["9 Mar 26", "10 Apr 27"]),
        ("h:mm AM/PM", [dt.time(9, 5), dt.time(17, 30)], ["9:05 AM", "5:30 PM"]),
        (PASS, [79, 80], ["79 FAIL", "80 PASS"]),
        ("General", [1234567890123, 12345678901], ["1.23457E+12", "12345678901"]),
    ],
)
def test_a_chat_chart_and_the_preview_show_the_same_text(
    tmp_path: Path, fmt: str, values: list[object], shown: list[str]
) -> None:
    path = tmp_path / "book.xlsx"
    _book(path, fmt, values)
    chart = read_chat_chart(path, "Sheet", "bar", "Amounts", "A2:A3", ["B1:B3"])
    cells = {(c[0], c[1]): c[2] for c in read_spreadsheet(path, None)["sheet"]["cells"]}
    assert chart["labels"] == shown == [cells[2, 1], cells[3, 1]]
