"""A chart's ticks and the numbers the workbook displays must use the same scale."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx import build_spreadsheet_tools


def _card(
    path: Path,
    cells: list[tuple[float, str]],
    *,
    second: list[tuple[float, str]] | None = None,
    top: int = 0,
) -> dict[str, Any]:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Sales"
    sheet.append(["Region", "Revenue", "Prior"])
    for row, (value, fmt) in enumerate(cells, start=2):
        sheet.cell(row, 1, f"Region {row - 1}")
        sheet.cell(row, 2, value).number_format = fmt
        if second:
            v, f = second[row - 2]
            sheet.cell(row, 3, v).number_format = f
    book.save(path)
    original = path.read_bytes()
    ranges = [f"B1:B{len(cells) + 1}"] + ([f"C1:C{len(cells) + 1}"] if second else [])
    show = {t.__name__: t for t in build_spreadsheet_tools(path.parent)}["ShowSpreadsheetChart"]
    try:
        return show(
            path=path.name,
            sheet="Sales",
            kind="bar",
            title="Rates",
            label_range=f"A2:A{len(cells) + 1}",
            series_ranges=ranges,
            top=top,
        )
    finally:
        assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("cells", "scaled", "unit", "labels"),
    [
        ([(10, '0"%"'), (20, r"0\%")], False, "%", ["10%", "20%"]),
        (
            [(0.1, "0%;[Red](0%);0%"), (-0.2, "0%;[Red](0%);0%"), (0, "0%;[Red](0%);0%")],
            True,
            "%",
            ["10%", "(20%)", "0%"],
        ),
        (
            [
                (10, '0"%";[Red](0"%");0"%"'),
                (-20, '0"%";[Red](0"%");0"%"'),
                (0, '0"%";[Red](0"%");0"%"'),
            ],
            False,
            "%",
            ["10%", "(20%)", "0%"],
        ),
        ([(0.1, "0%"), (0.2, "0%")], True, "%", ["10%", "20%"]),
        ([(10, "0"), (20, "0")], False, "", ["10", "20"]),
        ([(10, '0;0%;"none"'), (20, '0;0%;"none"')], False, "", ["10", "20"]),
    ],
)
def test_chart_preserves_storage_and_applies_display_scale(
    tmp_path: Path, cells: list[tuple[float, str]], scaled: bool, unit: str, labels: list[str]
) -> None:
    result = _card(tmp_path / "rates.xlsx", cells)
    assert result["percent"] is scaled and result["unit"] == unit
    assert result["series"][0]["values"] == [v for v, _ in cells]
    assert result["series"][0]["display"] == labels


@pytest.mark.parametrize("fmt", ['0"%"', "0%;[Red](0%);0%"])
def test_top_does_not_add_percentage_series(tmp_path: Path, fmt: str) -> None:
    with pytest.raises(ValueError, match="Percentages cannot be added up"):
        _card(tmp_path / "rates.xlsx", [(1, fmt), (2, fmt), (3, fmt)], top=1)


def test_mixed_percentage_point_and_fraction_series_are_not_plotted_together(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="same percentage or numeric scale"):
        _card(
            tmp_path / "rates.xlsx", [(10, '0"%"'), (20, '0"%"')], second=[(0.1, "0%"), (0.2, "0%")]
        )


@pytest.mark.parametrize("fmt", ["0%%", "0_%", "0*%", "0.00E+00%", "0,%"])
def test_ambiguous_or_repeated_scaling_is_not_guessed(tmp_path: Path, fmt: str) -> None:
    with pytest.raises(ValueError, match="percentage"):
        _card(tmp_path / "rates.xlsx", [(1, fmt), (2, fmt)])


def test_incompatible_scales_across_active_sections_are_not_combined(tmp_path: Path) -> None:
    fmt = '0%;0"%";0%'
    with pytest.raises(ValueError, match="same percentage or numeric scale"):
        _card(tmp_path / "rates.xlsx", [(0.1, fmt), (-20, fmt), (0, fmt)])


@pytest.mark.parametrize(
    ("fmt", "values", "scale", "display"),
    [
        ('0%;(0%);"-"', [0.2, 0], True, ["20%", "-"]),
        ("0.0%;(0.0%);0", [-0.2, 0], True, ["(20.0%)", "0"]),
        ('0"%";(0"%");"-"', [20, 0], False, ["20%", "-"]),
        ('0%;(0%);"-"', [0, 0], True, ["-", "-"]),
        ("[>=1]0%;0.0%", [0.5, 1], True, ["50.0%", "100%"]),
    ],
)
def test_a_separate_zero_display_keeps_the_percentage_scale(
    tmp_path: Path, fmt: str, values: list[float], scale: bool, display: list[str]
) -> None:
    result = _card(tmp_path / "rates.xlsx", [(v, fmt) for v in values])
    assert result["percent"] is scale and result["unit"] == "%"
    assert result["series"][0]["values"] == values
    assert result["series"][0]["display"] == display


def test_a_zero_display_does_not_make_percentages_additive(tmp_path: Path) -> None:
    fmt = '0%;(0%);"-"'
    with pytest.raises(ValueError, match="Percentages cannot be added up"):
        _card(tmp_path / "rates.xlsx", [(0, fmt), (0, fmt), (0, fmt)], top=1)


def test_a_neutral_zero_cannot_decide_between_two_different_nonzero_scales(tmp_path: Path) -> None:
    fmt = '0%;0"%";"-"'
    result = _card(tmp_path / "rates.xlsx", [(0.2, fmt), (0, fmt)])
    assert result["percent"] and result["series"][0]["display"] == ["20%", "-"]
    with pytest.raises(ValueError, match="same percentage or numeric scale"):
        _card(tmp_path / "rates.xlsx", [(0.2, fmt), (-20, fmt), (0, fmt)])
    with pytest.raises(ValueError, match="same percentage or numeric scale"):
        _card(tmp_path / "rates.xlsx", [(0, fmt), (0, fmt)])
