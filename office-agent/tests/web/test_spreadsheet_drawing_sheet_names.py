"""Worksheet names in saved chart references use Excel's doubled apostrophe syntax."""

from pathlib import Path

import pytest
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference

from coscribe.web.spreadsheet_preview import read_spreadsheet


@pytest.mark.parametrize("with_lookalike", [False, True])
def test_preview_plots_the_referenced_sheet_not_its_escaped_name(
    tmp_path: Path, with_lookalike: bool
) -> None:
    book = Workbook()
    summary = book.active
    assert summary is not None
    summary.title = "Summary"
    data = book.create_sheet("O'Brien")
    data.append(["Month", "Units"])
    data.append(["Jan", 12])
    data.append(["Feb", 31])
    if with_lookalike:
        other = book.create_sheet("O''Brien")
        other.append(["Another", "Series"])
        other.append(["Nov", 90])
        other.append(["Dec", 7])
    chart = BarChart()
    chart.title = "Sales by month"
    chart.add_data(Reference(data, min_col=2, min_row=2, max_row=3))
    chart.set_categories(Reference(data, min_col=1, min_row=2, max_row=3))
    summary["F1"], summary["F2"] = 20, 40
    chart.add_data(Reference(summary, min_col=6, min_row=1, max_row=2))
    chart.series[1].val.numRef.f = "Summary!$F$1:$F$2"  # ordinary unquoted reference
    summary.add_chart(chart, "A1")
    path = tmp_path / "source.xlsx"
    book.save(path)
    original = path.read_bytes()

    (drawing,) = read_spreadsheet(path, "Summary")["sheet"]["drawings"]
    assert drawing["series"] == [[12, 31], [20, 40]]
    assert drawing["labels"] == ["Jan", "Feb"]
    assert path.read_bytes() == original


@pytest.mark.parametrize("title", ["Data", "North West", "O''Brien"])
def test_preview_preserves_plain_names_and_each_literal_apostrophe(
    tmp_path: Path, title: str
) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = title
    sheet.append(["units", 5])
    sheet.append(["boxes", 8])
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=2))
    chart.set_categories(Reference(sheet, min_col=1, min_row=1, max_row=2))
    sheet.add_chart(chart, "D2")
    path = tmp_path / "source.xlsx"
    book.save(path)

    (drawing,) = read_spreadsheet(path, title)["sheet"]["drawings"]
    assert drawing["series"] == [[5, 8]] and drawing["labels"] == ["units", "boxes"]
