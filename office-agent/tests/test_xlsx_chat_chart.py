from pathlib import Path

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx.chat_chart import read_chat_chart


@pytest.fixture
def book_path(tmp_path: Path) -> Path:
    path = tmp_path / "scores.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Scores"
    sheet.append(["Month", "Actual", "Target", "Rate", "Pending", "Flag"])
    sheet.append(["Jan", 8, 10, 0.8, "=B2/C2", True])
    sheet.append(["Feb", 11, 10, 1.1, None, False])
    for cell in sheet["D"][1:]:
        cell.number_format = "0%"
    workbook.save(path)
    workbook.close()
    return path


def test_reads_vertical_series_and_preserves_the_numeric_scale(book_path: Path) -> None:
    chart = read_chat_chart(
        book_path, "Scores", "bar", "  Monthly scores  ", "$a$2:$a$3", ["B1:B3", "C1:C3"],
        " points ",
    )
    assert chart == {
        "version": 1,
        "kind": "bar",
        "title": "Monthly scores",
        "unit": "points",
        "percent": False,
        "sheet": "Scores",
        "label_range": "A2:A3",
        "labels": ["Jan", "Feb"],
        "series": [
            {"name": "Actual", "range": "B1:B3", "values": [8, 11], "display": ["8", "11"]},
            {"name": "Target", "range": "C1:C3", "values": [10, 10], "display": ["10", "10"]},
        ],
    }


@pytest.mark.parametrize("address", ["A:A", "A2:B3", "XFE2:XFE3", "A1048576:A1048577", "A2:A26"])
def test_rejects_invalid_category_ranges(book_path: Path, address: str) -> None:
    with pytest.raises(ValueError, match="single row or column"):
        read_chat_chart(book_path, "Scores", "line", "Scores", address, ["B1:B3"])


@pytest.mark.parametrize("series", [["E1:E3"], ["F1:F3"]])
def test_rejects_missing_cached_values_and_booleans(book_path: Path, series: list[str]) -> None:
    with pytest.raises(ValueError, match="needs a number"):
        read_chat_chart(book_path, "Scores", "bar", "Scores", "A2:A3", series)


def test_rejects_mixed_numeric_and_percentage_series(book_path: Path) -> None:
    with pytest.raises(ValueError, match="same percentage or numeric scale"):
        read_chat_chart(book_path, "Scores", "line", "Scores", "A2:A3", ["B1:B3", "D1:D3"])


def test_only_bar_charts_allow_one_category(book_path: Path) -> None:
    chart = read_chat_chart(book_path, "Scores", "bar", "Scores", "A2", ["B1:B2"])
    assert chart["labels"] == ["Jan"]
    with pytest.raises(ValueError, match="2 to 24 cells"):
        read_chat_chart(book_path, "Scores", "line", "Scores", "A2", ["B1:B2"])
