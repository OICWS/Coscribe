"""A chart takes one rectangular source, even when the sheet name contains punctuation."""

import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx.build import modify_workbook

_CHART = {"op": "chart", "sheet": "Charts", "kind": "column", "at": "G2"}


def _input(root: Path, name: str = "Data") -> Path:
    path = root / "chart-input.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = name
    sheet.append(["Period", "B", "Excluded", "D", "E"])
    sheet.append(["Q3", 1, 100, 10, 20])
    sheet.append(["Q4", 2, 200, 40, 80])
    book.create_sheet("Charts")
    book.save(path)
    return path


@pytest.mark.parametrize(
    "source",
    [
        "Data!A1:B3,Data!D1:E3",
        "Data!A1:B3,D1:E3",
        "A1:B3,D1:E3",
        "'Data'!A1:B3,'Data'!D1:E3",
        "Missing!A1:B3,Data!D1:E3",
        "Missing!A1:B3:C4",
        "Missing!A0:B3",
        "Missing!B3:A1",
        "Data:Charts!A1:B3",
        "Missing!A1:XFE3",
        "Missing!A1:B1048577",
        "'Data!A1:B3",
    ],
)
def test_invalid_source_precedes_sheet_lookup(tmp_path: Path, source: str) -> None:
    path = _input(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="one rectangular range.*columns") as error:
        modify_workbook(path, [{**_CHART, "source": source}])
    assert "No sheet" not in str(error.value)
    assert path.read_bytes() == before


def test_a_valid_source_on_a_missing_sheet(tmp_path: Path) -> None:
    path = _input(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="No sheet 'Missing'"):
        modify_workbook(path, [{**_CHART, "source": "Missing!A1:B3"}])
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "name,source,columns",
    [
        ("Data", "Data!A1:B3", None),
        ("Data", "Data!A1:E3", ["B", "D"]),
        ("O'Brien!, Q4", "'O''Brien!, Q4'!A1:B3", None),
        ("Data", "Data!$A$1:$B$3", None),
    ],
)
def test_chart_series_in_saved_file(
    tmp_path: Path, name: str, source: str, columns: list[str] | None
) -> None:
    path = _input(tmp_path, name)
    op = {**_CHART, "source": source}
    modify_workbook(path, [{**op, "columns": columns} if columns else op])
    prefix = "'" + name.replace("'", "''") + "'!"
    expected = [f"{prefix}${col}$2:${col}$3" for col in columns or ["B"]]
    chart = load_workbook(path)["Charts"]._charts[0]
    assert [s.val.numRef.f for s in chart.series] == expected
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("xl/charts/chart1.xml"))
    refs = root.findall(".//{*}ser/{*}val/{*}numRef/{*}f")
    assert [ref.text for ref in refs] == expected
