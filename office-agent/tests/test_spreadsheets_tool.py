"""The Excel tools as the agent calls them, bound to a workspace.

What the blocks and operations do is in test_xlsx_blocks.py.
"""

import concurrent.futures
import re
import threading
from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_xlsx import read_sheet
from openpyxl import Workbook, load_workbook
from openpyxl.workbook.defined_name import DefinedName

from coscribe.runtime import get_tool_metadata
from coscribe.tools.office.xlsx import build_spreadsheet_tools

_SCORES = [["name", "score"], ["Alice", 9], ["Bob", 7]]


def _tools(root: Path, **kwargs: object) -> dict[str, object]:
    return {tool.__name__: tool for tool in build_spreadsheet_tools(root, **kwargs)}  # type: ignore[arg-type, attr-defined]


def _scores(tools: dict[str, object], path: str, sheet: str = "Scores") -> None:
    tools["WriteCells"](path=path, blocks=[{"sheet": sheet, "rows": _SCORES}])  # type: ignore[operator]


def test_the_agent_has_the_excel_tools(tmp_path: Path) -> None:
    tools = _tools(tmp_path)

    assert sorted(tools) == [
        "EditSpreadsheet",
        "ReadSpreadsheet",
        "RecalculateSpreadsheet",
        "ShowSpreadsheetChart",
        "WriteCells",
    ]
    for name in ("ReadSpreadsheet", "ShowSpreadsheetChart"):
        assert get_tool_metadata(tools[name]).risk_category == "READ"
    for name in ("RecalculateSpreadsheet", "WriteCells", "EditSpreadsheet"):
        metadata = get_tool_metadata(tools[name])
        assert metadata.risk_category == "WRITE_LOCAL" and metadata.requires_approval is True


def test_a_written_table_reads_back(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    _scores(tools, "report.xlsx")

    text = tools["ReadSpreadsheet"](path="report.xlsx", sheet="Scores")  # type: ignore[operator]

    assert "| name | score |" in text and "| Alice | 9 |" in text and "| Bob | 7 |" in text


def test_reading_without_a_sheet_shows_every_sheet_under_its_name(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    _scores(tools, "report.xlsx")
    tools["WriteCells"](path="report.xlsx", blocks=[{"sheet": "Raw", "rows": [["x"], [1]]}])  # type: ignore[operator]

    text = tools["ReadSpreadsheet"](path="report.xlsx")  # type: ignore[operator]

    assert "## Scores" in text and "## Raw" in text and "| 1 |" in text


def test_an_unknown_sheet_is_refused_with_the_real_names(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    _scores(tools, "report.xlsx")

    with pytest.raises(ValueError, match="Scores"):
        tools["ReadSpreadsheet"](path="report.xlsx", sheet="Nope")  # type: ignore[operator]


def test_recalc_xlsx_computes_a_workbook_written_some_other_way(tmp_path: Path) -> None:
    book = Workbook()
    book.active.append(["a", "b", "sum"])
    book.active.append([3, 4, "=SUM(A2:B2)"])
    book.save(tmp_path / "report.xlsx")

    result = _tools(tmp_path)["RecalculateSpreadsheet"](path="report.xlsx")  # type: ignore[operator]

    assert result["status"] == "success" and result["total_formulas"] == 1
    assert result["receipt"] == {
        "requested": [],
        "allowed_consequences": ["recalculated Sheet!C2"],
        "collateral": [],
    }
    assert load_workbook(tmp_path / "report.xlsx", data_only=True)["Sheet"]["C2"].value == 7


def test_recalc_xlsx_on_a_missing_file_says_so(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not exist"):
        _tools(tmp_path)["RecalculateSpreadsheet"](path="missing.xlsx")  # type: ignore[operator]


def test_concurrent_writes_to_one_workbook_all_land(tmp_path: Path) -> None:
    """One model message's tool calls run at once; unserialized, two saves of the same file
    raced and one corrupted it or undid the other."""
    tools = _tools(tmp_path)
    names = [f"Sheet{i}" for i in range(8)]

    def write(name: str) -> object:
        return tools["WriteCells"](  # type: ignore[operator]
            path="concurrent.xlsx", blocks=[{"sheet": name, "rows": [[name, 1]]}]
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, names))

    assert set(load_workbook(tmp_path / "concurrent.xlsx").sheetnames) >= set(names)


def test_a_read_during_a_write_never_sees_a_half_written_file(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    tools["WriteCells"](path="r.xlsx", blocks=[{"sheet": "S1", "rows": [[1, "=A1*2"]]}])  # type: ignore[operator]
    failures: list[str] = []
    done = threading.Event()

    def reader() -> None:
        while not done.is_set():
            try:
                tools["ReadSpreadsheet"](path="r.xlsx", sheet="S1")  # type: ignore[operator]
            except Exception as exc:  # noqa: BLE001 -- recording what a reader would see
                failures.append(f"{type(exc).__name__}: {exc}")

    thread = threading.Thread(target=reader)
    thread.start()
    for index in range(4):
        tools["WriteCells"](  # type: ignore[operator]
            path="r.xlsx", blocks=[{"sheet": f"T{index}", "rows": [[1, "=A1*2"]]}]
        )
    done.set()
    thread.join()

    assert failures == []


def test_an_extra_writable_folder_takes_a_workbook_and_a_readable_one_refuses_it(
    tmp_path: Path,
) -> None:
    shared, downloads = tmp_path / "shared", tmp_path / "downloads"
    shared.mkdir()
    downloads.mkdir()
    tools = _tools(tmp_path / "ws", extra_writable=[shared], extra_readable=[downloads])

    _scores(tools, str(shared / "report.xlsx"))

    assert "| Alice | 9 |" in tools["ReadSpreadsheet"](path=str(shared / "report.xlsx"))  # type: ignore[operator]
    with pytest.raises(PermissionError):
        _scores(tools, str(downloads / "report.xlsx"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("00123", "00123"),
        ("6222021234567890123", "6222021234567890123"),
        ("1e5", "1e5"),
        ("1_000", "1_000"),
        ("NaN", "NaN"),
        ("inf", "inf"),
        ("１２３", "１２３"),
        ("42", 42),
        ("  42  ", 42),
        ("-7", -7),
        ("3.10", 3.1),
        ("0.5", 0.5),
        ("123456789012345", 123456789012345),
    ],
)
def test_cells_only_become_numbers_when_they_are_plain_numbers(text: str, expected: object) -> None:
    """Real data loss: an ID like 00123 became 123 and a 19-digit card
    number a rounded float."""
    from coscribe.tools.office.xlsx.helpers import _coerce_cell

    assert _coerce_cell(text) == expected
    assert type(_coerce_cell(text)) is type(expected)


def test_reading_a_workbook_says_new_figures_join_the_row_already_there(tmp_path: Path) -> None:
    """Asked to add a delivery for a customer the sheet listed, the agent inserted a new row
    with openpyxl's insert_rows, and every total below it summed the wrong rows."""
    tools = _tools(tmp_path)
    _scores(tools, "report.xlsx")

    text = tools["ReadSpreadsheet"](path="report.xlsx")  # type: ignore[operator]

    assert "existing row" in text and "insert_rows" in text


def test_chat_chart_reads_horizontal_percent_ranges_without_writing(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "September"
    sheet.append(["Week", "Week 1", "Week 2", "Week 3"])
    sheet.append(["Actual", -0.034, 0, 0.087])
    for cell in sheet["B2:D2"][0]:
        cell.number_format = "0.0%"
    path = tmp_path / "report.xlsx"
    book.save(path)
    before = path.read_bytes()

    chart = _tools(tmp_path)["ShowSpreadsheetChart"](  # type: ignore[operator]
        path="report.xlsx",
        sheet="September",
        kind="line",
        title="Actual rate",
        label_range="B1:D1",
        series_ranges=["A2:D2"],
    )

    assert chart == {
        "version": 1,
        "kind": "line",
        "title": "Actual rate",
        "unit": "%",
        "percent": True,
        "path": "report.xlsx",
        "sheet": "September",
        "label_range": "B1:D1",
        "labels": ["Week 1", "Week 2", "Week 3"],
        "series": [
            {
                "name": "Actual",
                "range": "A2:D2",
                "values": [-0.034, 0, 0.087],
                "display": ["-3.4%", "0.0%", "8.7%"],
            }
        ],
    }
    assert path.read_bytes() == before


@pytest.mark.parametrize("bad_range", ["A1:A1000000", "B1:C2", "B1:B4", "C1:C3"])
def test_chat_chart_refuses_unbounded_or_incomplete_series(
    tmp_path: Path,
    bad_range: str,
) -> None:
    _scores(_tools(tmp_path), "report.xlsx")
    with pytest.raises(ValueError):
        _tools(tmp_path)["ShowSpreadsheetChart"](  # type: ignore[operator]
            path="report.xlsx",
            sheet="Scores",
            kind="bar",
            title="Scores",
            label_range="A2:A3",
            series_ranges=[bad_range],
        )


def test_chat_chart_of_a_workbook_in_another_folder_keeps_its_absolute_path(tmp_path: Path) -> None:
    outside = tmp_path / "downloads"
    outside.mkdir()
    book = Workbook()
    book.active.append(["Month", "Sales"])
    book.active.append(["Jan", 3])
    book.save(outside / "sales.xlsx")
    tools = {
        t.__name__: t
        for t in build_spreadsheet_tools(tmp_path / "workspace", extra_readable=[outside])
    }

    chart = tools["ShowSpreadsheetChart"](  # type: ignore[operator]
        path=str(outside / "sales.xlsx"),
        sheet="Sheet",
        kind="bar",
        title="Sales",
        label_range="A2",
        series_ranges=["B1:B2"],
    )

    assert chart["path"] == str((outside / "sales.xlsx").resolve())


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (["A | B", "C"], ["A", "B | C"]),
        (["A|B", "C"], ["A\\|B", "C"]),
        (["A\\", "B"], ["A", "\\B"]),
        (["A\nB", "C"], ["A<br>B", "C"]),
        (["A\nB", "C"], ["A B", "C"]),
    ],
)
def test_two_rows_that_differ_read_differently(
    tmp_path: Path, first: list[str], second: list[str]
) -> None:
    tools = _tools(tmp_path)
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(first)
    sheet.append(second)
    book.save(tmp_path / "t.xlsx")
    text = tools["ReadSpreadsheet"](path="t.xlsx", sheet="Sheet")  # type: ignore[operator]
    one, other = text.split("\n\n")[0].splitlines()
    assert one != other
    for row in (one, other):
        assert row.startswith("| ") and len(re.findall(r"(?<!\\)(?:\\\\)*\|", row)) == 3


def test_a_text_that_looks_like_an_escape_is_written_and_read_as_it_is(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    texts = ["Lot_x0041_7", "_x005F_", "Box005F_R12", "=1+1"]
    for path in ("new.xlsx", "old.xlsx"):
        if path == "old.xlsx":
            _scores(tools, path, "S")
        tools["WriteCells"](  # type: ignore[operator]
            path=path, blocks=[{"sheet": "S", "at": "E1", "rows": [[text] for text in texts]}]
        )
        cells = read_sheet((tmp_path / path).read_bytes(), "S", "E1:E4").cells
        assert [cell.value or cell.formula for cell in cells] == texts
        assert "Lot_x0041_7" in tools["ReadSpreadsheet"](path=path)  # type: ignore[operator]


def test_a_dynamic_print_area_stays_until_another_one_is_set(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet["A1"] = 1
    area = DefinedName("_xlnm.Print_Area", attr_text="OFFSET(Sheet!$A$1,0,0,5,4)")
    sheet.defined_names["_xlnm.Print_Area"] = area
    book.save(tmp_path / "p.xlsx")

    def saved() -> list[str]:
        with ZipFile(tmp_path / "p.xlsx") as archive:
            text = archive.read("xl/workbook.xml").decode()
        return re.findall(r"<definedName [^>]*Print_Area[^>]*>(.*?)<", text)

    row = {"op": "cols", "sheet": "Sheet", "cols": "A:A", "width": 20}
    tools["EditSpreadsheet"](path="p.xlsx", ops=[row])  # type: ignore[operator]
    assert saved() == ["OFFSET(Sheet!$A$1,0,0,5,4)"]
    rename = {"op": "rename_sheet", "sheet": "Sheet", "name": "Bay 9"}
    tools["EditSpreadsheet"](path="p.xlsx", ops=[rename])  # type: ignore[operator]
    assert saved() == ["OFFSET('Bay 9'!$A$1,0,0,5,4)"]
    page = {"op": "print", "sheet": "Bay 9", "area": "A1:B2"}
    tools["EditSpreadsheet"](path="p.xlsx", ops=[page])  # type: ignore[operator]
    assert saved() == ["'Bay 9'!$A$1:$B$2"]
