"""Selecting scatter series must not replace the requested independent x range."""

from io import BytesIO
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx.engine_objects import apply_ops


def _chart(options: dict[str, Any]) -> list[tuple[str | None, str | None]]:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Data"
    for row in [("Run", "Temperature", "Pressure"), (101, 35, 3.8), (102, 40, 4.2), (103, 45, 4.8)]:
        sheet.append(row)
    times = book.create_sheet("Time")
    for value in ["Elapsed minutes", 0, 30, 90]:
        times.append([value])
    apply_ops(
        book,
        [
            {
                "op": "chart",
                "sheet": "Data",
                "kind": "scatter",
                "source": "Data!A1:C4",
                "at": "E2",
                **options,
            }
        ],
    )
    output = BytesIO()
    book.save(output)
    with ZipFile(output) as package:
        chart = ET.fromstring(package.read("xl/charts/chart1.xml"))
    return [
        (s.findtext("{*}xVal/{*}numRef/{*}f"), s.findtext("{*}yVal/{*}numRef/{*}f"))
        for s in chart.findall(".//{*}ser")
    ]


_TIME = "'Time'!$A$2:$A$4"
_A, _B, _C = (f"'Data'!${col}$2:${col}$4" for col in "ABC")


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"x": "Time!A2:A4", "columns": ["C"]}, [(_TIME, _C)]),
        ({"x": "Time!A2:A4", "columns": ["C", "A"]}, [(_TIME, _C), (_TIME, _A)]),
        ({"x": "Time!A2:A4"}, [(_TIME, _A), (_TIME, _B), (_TIME, _C)]),
        ({"columns": ["C"]}, [(_A, _C)]),
        ({}, [(_A, _B), (_A, _C)]),
    ],
)
def test_saved_scatter_series_bindings(
    options: dict[str, Any], expected: list[tuple[str, str]]
) -> None:
    assert _chart(options) == expected


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"x": "Time!A2:A3", "columns": ["C"]}, "one column as long"),
        ({"x": "Time!A2:A4", "columns": ["D"]}, "not series columns"),
        ({"columns": ["A"]}, "not series columns"),
        ({"kind": "line", "x": "Time!A2:A4", "columns": ["C"]}, "scatter"),
        ({"by_rows": True, "x": "Time!A2:A4", "columns": ["C"]}, "by_rows"),
    ],
)
def test_invalid_range_or_orientation_is_not_silently_ignored(
    options: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _chart(options)


def test_selected_series_cache_and_other_chart_are_preserved() -> None:
    from coscribe.tools.office.xlsx.engine_objects import refresh_chart_caches

    book = Workbook()
    base = book.active
    assert base is not None
    base.title = "Prior"
    for row in [("A", "B"), (1, 7), (2, 9)]:
        base.append(row)
    data = book.create_sheet("Data")
    for row in [("Run", "Temperature", "Pressure"), (101, 35, 3.8), (102, 40, 4.2)]:
        data.append(row)
    times = book.create_sheet("Time")
    for value in ["Minutes", 0, 30]:
        times.append([value])

    def chart_parts() -> list[bytes]:
        refresh_chart_caches(book)
        output = BytesIO()
        book.save(output)
        with ZipFile(output) as package:
            return [
                package.read(name)
                for name in sorted(package.namelist())
                if name.startswith("xl/charts/chart") and name.endswith(".xml")
            ]

    apply_ops(
        book, [{"op": "chart", "kind": "scatter", "sheet": "Prior", "source": "A1:B3", "at": "D2"}]
    )
    (original,) = chart_parts()
    values = [list(sheet.values) for sheet in book.worksheets]
    apply_ops(
        book,
        [
            {
                "op": "chart",
                "kind": "scatter",
                "sheet": "Data",
                "source": "Data!A1:C3",
                "at": "E2",
                "x": "Time!A2:A3",
                "columns": ["C"],
            }
        ],
    )
    same, added = chart_parts()
    assert same == original
    assert [list(sheet.values) for sheet in book.worksheets] == values
    (series,) = ET.fromstring(added).findall(".//{*}ser")
    for axis, ref, points in (
        ("xVal", "'Time'!$A$2:$A$3", ["0", "30"]),
        ("yVal", "'Data'!$C$2:$C$3", ["3.8", "4.2"]),
    ):
        node = series.find(f"{{*}}{axis}/{{*}}numRef")
        assert node is not None
        assert node.findtext("{*}f") == ref
        assert [p.text for p in node.findall("{*}numCache/{*}pt/{*}v")] == points
