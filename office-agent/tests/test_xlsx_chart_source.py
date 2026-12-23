"""A chart takes one rectangular source, even when the sheet name contains punctuation."""

import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx import build_spreadsheet_tools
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


def _chart_ids(root: Path, ids: list[str]) -> Path:
    path = root / "orders.xlsx"
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Data"
    sheet.append(["Category", "Count", "Code", "Share", "Check"])
    for n, code in enumerate(ids):
        sheet.append([code, ("430", "2,175", "-2")[n], code, "12.5%"])
    sheet["E2"] = "=EXACT(C2,C3)"
    sheet["E3"] = "=LEN(C4)"
    book.create_sheet("Charts")
    book.save(path)
    return path


@pytest.mark.parametrize(
    "code",
    [
        "90418026098765371",
        "00004172",
        "00",
        "-007",
        "+000",
        "84,723,650,192,846,571",
        "００１２０",
        "+００,１２０",
        "123,456,789,012,345,000",
    ],
)
@pytest.mark.parametrize("selected", [False, True])
def test_chart_refuses_to_retype_a_lossy_series_cell(
    tmp_path: Path, code: str, selected: bool
) -> None:
    path = _chart_ids(tmp_path, ["46", code, "0"])
    original = path.read_bytes()
    edit = next(t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "EditSpreadsheet")
    op = {**_CHART, "source": "Data!A1:D4"}
    with pytest.raises(ValueError, match=r"Data!C3.*columns"):
        edit(path=path.name, ops=[{**op, "columns": ["B", "C"]} if selected else op])
    assert path.read_bytes() == original
    assert list(tmp_path.glob("*.xlsx")) == [path]


def test_chart_leaves_identifiers_outside_selected_values_alone(tmp_path: Path) -> None:
    ids = ["90418026098765371", "90418026098765372", "00004172"]
    path = _chart_ids(tmp_path, ids)
    edit = next(t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "EditSpreadsheet")
    report = edit(path=path.name, ops=[{**_CHART, "source": "Data!A1:D4", "columns": ["B", "D"]}])
    receipt = report["receipt"]
    assert "chart Charts!G2" in receipt["requested"] and receipt["collateral"] == []
    assert {s for s in receipt["allowed_consequences"] if s.startswith("cell ")} == {
        f"cell Data!{col}{row}" for col in ("B", "D") for row in (2, 3, 4)
    }
    book = load_workbook(path)
    sheet = book["Data"]
    with zipfile.ZipFile(path) as archive:
        chart = ElementTree.fromstring(archive.read("xl/charts/chart1.xml"))
    assert len(chart.findall(".//{*}ser")) == 2
    assert [sheet[f"A{r}"].value for r in range(2, 5)] == ids
    assert [sheet[f"C{r}"].value for r in range(2, 5)] == ids
    assert [sheet[f"B{r}"].value for r in range(2, 5)] == [430, 2175, -2]
    assert [sheet[f"D{r}"].value for r in range(2, 5)] == [0.125] * 3
    assert sheet["E2"].value == "=EXACT(C2,C3)" and sheet["E3"].value == "=LEN(C4)"
    cached = load_workbook(path, data_only=True)["Data"]
    assert cached["E2"].value is False and cached["E3"].value == 8


@pytest.mark.parametrize(
    "values,numbers",
    [
        (["0", "-15", "+5"], [0, -15, 5]),
        (["０", "１,２４０", "-２,１７５"], [0, 1240, -2175]),
        (
            ["123,456,789,012,345", "123,456,789,012,340,000", "-１２００"],
            [123456789012345, 123456789012340000, -1200],
        ),
        (
            ["123456789012345", "1234567890123450", "-123456789012345"],
            [123456789012345, 1234567890123450, -123456789012345],
        ),
    ],
)
def test_chart_still_converts_ordinary_exact_integers(
    tmp_path: Path, values: list[str], numbers: list[int]
) -> None:
    path = _chart_ids(tmp_path, values)
    edit = next(t for t in build_spreadsheet_tools(tmp_path) if t.__name__ == "EditSpreadsheet")
    edit(path=path.name, ops=[{**_CHART, "source": "Data!A1:C4", "columns": ["C"]}])
    sheet = load_workbook(path)["Data"]
    assert [sheet[f"C{r}"].value for r in range(2, 5)] == numbers
