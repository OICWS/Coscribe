"""The preview reads a worksheet's charts, widths and alignment by the settings the file has."""

from __future__ import annotations

import datetime as dt
import zipfile
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.data_source import NumData, NumVal
from openpyxl.styles import Alignment

from coscribe.web.spreadsheet_preview import read_spreadsheet


def _chart(kind: type[Any], sheet: Any, last: int, columns: int = 1) -> Any:
    chart = kind()
    chart.add_data(Reference(sheet, min_col=2, max_col=1 + columns, min_row=2, max_row=last))
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=last))
    return chart


def _book(values: list[Any]) -> tuple[Workbook, Any]:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Data"
    sheet.append(["Month", "Units"])
    for i, value in enumerate(values):
        sheet.append([f"M{i + 1}", value])
    return book, sheet


def _drawn(book: Workbook, path: Path, name: str = "Data") -> dict[str, Any]:
    book.save(path)
    before = path.read_bytes()
    (drawing,) = read_spreadsheet(path, name)["sheet"]["drawings"]
    assert path.read_bytes() == before
    return drawing


@pytest.mark.parametrize("visible_only", [True, False])
def test_a_hidden_row_is_drawn_only_when_the_chart_asks_for_it(
    tmp_path: Path, visible_only: bool
) -> None:
    book, sheet = _book([18, 99, 20])
    sheet.row_dimensions[3].hidden = True
    chart = _chart(LineChart, sheet, 4)
    chart.visible_cells_only = visible_only
    # The data's own sheet decides, not the one the chart is on.
    book.create_sheet("Brief").add_chart(chart, "A1")
    drawing = _drawn(book, tmp_path / "book.xlsx", "Brief")
    assert drawing["series"] == [[18, 20] if visible_only else [18, 99, 20]]
    assert drawing["labels"] == (["M1", "M3"] if visible_only else ["M1", "M2", "M3"])


def test_a_series_in_a_hidden_column_takes_no_room(tmp_path: Path) -> None:
    book, sheet = _book([5, 6])
    for row, extra in enumerate([7, 8], 2):
        sheet.cell(row, 3, extra)
    sheet.column_dimensions.group("B", "B", hidden=True)
    sheet.add_chart(_chart(BarChart, sheet, 3, columns=2), "E2")
    assert _drawn(book, tmp_path / "book.xlsx")["series"] == [[7, 8]]


def test_a_hidden_value_does_not_come_back_from_the_charts_own_copy(tmp_path: Path) -> None:
    book, sheet = _book([99, None])
    sheet.row_dimensions[2].hidden = True
    chart = _chart(BarChart, sheet, 3)
    points = [NumVal(idx=0, v="99")]
    chart.series[0].val.numRef.numCache = NumData(ptCount=2, pt=points)
    sheet.add_chart(chart, "D2")
    assert _drawn(book, tmp_path / "book.xlsx")["series"] == [[None]]


@pytest.mark.parametrize(
    ("blanks", "values", "connected"),
    [("gap", [40, None, 80], False), ("zero", [40, 0, 80], False), ("span", [40, None, 80], True)],
)
def test_an_empty_cell_follows_the_charts_setting(
    tmp_path: Path, blanks: str, values: list[Any], connected: bool
) -> None:
    book, sheet = _book([40, None, 80])
    chart = _chart(LineChart, sheet, 4)
    chart.display_blanks = blanks
    sheet.add_chart(chart, "D2")
    drawing = _drawn(book, tmp_path / "book.xlsx")
    assert drawing["series"] == [values] and drawing["connectGaps"] is connected


@pytest.mark.parametrize("axis", ["y_axis", "x_axis"])
def test_a_reversed_axis_is_named(tmp_path: Path, axis: str) -> None:
    book, sheet = _book([1, 2])
    chart = _chart(LineChart, sheet, 3)
    getattr(chart, axis).scaling.orientation = "maxMin"
    sheet.add_chart(chart, "D2")
    drawing = _drawn(book, tmp_path / "book.xlsx")
    assert (drawing["reversed"], drawing["categoriesReversed"]) == (
        axis == "y_axis",
        axis == "x_axis",
    )


def test_categories_show_their_number_format(tmp_path: Path) -> None:
    book, sheet = _book([1, 2])
    for row, day in enumerate([dt.date(2026, 12, 1), dt.date(2026, 12, 2)], 2):
        sheet.cell(row, 1, day).number_format = "d mmm"
    sheet.add_chart(_chart(BarChart, sheet, 3), "D2")
    assert _drawn(book, tmp_path / "book.xlsx")["labels"] == ["1 Dec", "2 Dec"]


def test_a_column_without_a_width_takes_the_sheets(tmp_path: Path) -> None:
    made, path = tmp_path / "made.xlsx", tmp_path / "book.xlsx"
    book, sheet = _book([1])
    sheet.sheet_format.defaultColWidth = 30
    sheet.column_dimensions["C"].width = 13
    sheet.column_dimensions["D"].hidden = True
    sheet.column_dimensions["B"].outlineLevel = 1
    book.save(made)
    with zipfile.ZipFile(made) as old, zipfile.ZipFile(path, "w") as new:
        for name in old.namelist():
            part = old.read(name)
            if name == "xl/worksheets/sheet1.xml":
                start = part.index(b"<cols>")
                part = (
                    part[:start]
                    + b'<cols><col min="2" max="2" outlineLevel="1"/><col min="3" max="3" '
                    + b'width="13" customWidth="1"/><col min="4" max="4" hidden="1"/></cols>'
                    + part[part.index(b"</cols>") + 7 :]
                )
            new.writestr(name, part)
    shown = read_spreadsheet(path, None)["sheet"]
    assert shown["columnWidth"] == 215
    assert shown["columns"] == [[2, 2, 215], [3, 3, 96], [4, 4, 0]]


def test_general_alignment_is_the_same_as_none(tmp_path: Path) -> None:
    book, sheet = _book([2784])
    sheet["B2"].alignment = Alignment(horizontal="general", wrap_text=True)
    sheet["A2"].alignment = Alignment(horizontal="center")
    path = tmp_path / "book.xlsx"
    book.save(path)
    shown = read_spreadsheet(path, None)["sheet"]
    styles = {(c[0], c[1]): shown["styles"].get(c[4]) for c in shown["cells"]}
    assert styles[2, 2]["align"] is None and styles[2, 1]["align"] == "center"
