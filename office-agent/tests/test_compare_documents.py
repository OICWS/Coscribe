"""CompareDocuments: what changed between two versions of an office file, by place, one inserted
item read as one change."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation
from pptx.util import Inches

from coscribe.runtime import get_tool_metadata
from coscribe.tools import _compare_documents, build_convert_tools
from coscribe.tools._compare_documents import build_compare_documents_tools


def _compare(root: Path, before: str, after: str) -> dict[str, Any]:
    (tool,) = build_compare_documents_tools(root)
    result: dict[str, Any] = tool(before=before, after=after)
    return result


def _word(path: Path, paragraphs: list[str], rows: list[list[str]]) -> None:
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            table.cell(r, c).text = text
    document.save(str(path))


def test_word_paragraphs_and_table_rows_by_place(tmp_path: Path) -> None:
    intro = "Sales grew in every region this quarter."
    _word(
        tmp_path / "v1.docx",
        [intro, "", "The north led with 40 units.", "Costs were flat."],
        [["Region", "Units"], ["North", "40"]],
    )
    _word(
        tmp_path / "v2.docx",
        [
            intro,
            "A new paragraph about hiring plans.",
            "The north led with 45 units.",
            "Costs were flat.",
        ],
        [["Region", "Units"], ["North", "45"]],
    )

    result = _compare(tmp_path, "v1.docx", "v2.docx")

    assert (result["added"], result["removed"], result["changed"]) == (1, 0, 2)
    assert result["changes"] == [
        {
            "change": "added",
            "where": {"paragraph": 2},
            "after": "A new paragraph about hiring plans.",
        },
        {
            "change": "changed",
            "where": {"paragraph": 3},
            "before": "The north led with 40 units.",
            "after": "The north led with 45 units.",
        },
        {
            "change": "changed",
            "where": {"table": 1, "row": 2},
            "before": "North | 40",
            "after": "North | 45",
        },
    ]
    assert result["before"] == "v1.docx" and "changes_not_listed" not in result


def test_an_unlike_replacement_is_one_removed_and_one_added(tmp_path: Path) -> None:
    _word(tmp_path / "a.docx", ["Keep this.", "Quarterly revenue by region."], [["x"]])
    _word(tmp_path / "b.docx", ["Keep this.", "Zebra."], [["x"]])

    changes = _compare(tmp_path, "a.docx", "b.docx")["changes"]

    assert changes == [
        {"change": "removed", "where": {"paragraph": 2}, "before": "Quarterly revenue by region."},
        {"change": "added", "where": {"paragraph": 2}, "after": "Zebra."},
    ]


def test_an_inserted_item_like_its_edited_neighbours_shifts_no_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    regions = [("North", 100), ("South", 200), ("West", 300)]
    _word(tmp_path / "a.docx", [f"{r} region revenue: {n}" for r, n in regions], [["x"]])
    _word(
        tmp_path / "b.docx",
        ["East region revenue: 50", *(f"{r} region revenue: {n + 1}" for r, n in regions)],
        [["x"]],
    )

    changes = _compare(tmp_path, "a.docx", "b.docx")["changes"]

    assert [(c["change"], c["where"], c.get("before"), c.get("after")) for c in changes] == [
        ("added", {"paragraph": 1}, None, "East region revenue: 50"),
        ("changed", {"paragraph": 2}, "North region revenue: 100", "North region revenue: 101"),
        ("changed", {"paragraph": 3}, "South region revenue: 200", "South region revenue: 201"),
        ("changed", {"paragraph": 4}, "West region revenue: 300", "West region revenue: 301"),
    ]

    # Past the size the full alignment is worth, the first alike item in order is taken.
    monkeypatch.setattr(_compare_documents, "_ALIGNED", 0)
    _word(tmp_path / "c.docx", ["Keep this.", "The fee is 10.", "Zebra."], [["x"]])
    _word(tmp_path / "d.docx", ["Keep this.", "New words entirely.", "The fee is 12."], [["x"]])

    changes = _compare(tmp_path, "c.docx", "d.docx")["changes"]

    assert [(c["change"], c["where"]) for c in changes] == [
        ("added", {"paragraph": 2}),
        ("changed", {"paragraph": 3}),
        ("removed", {"paragraph": 3}),
    ]


def _book(path: Path, sheets: dict[str, dict[str, Any]]) -> None:
    book = Workbook()
    book.remove(book.active)
    for name, cells in sheets.items():
        sheet = book.create_sheet(name)
        for ref, value in cells.items():
            sheet[ref] = value
    book.save(path)


def test_excel_cells_by_sheet_and_whole_sheets(tmp_path: Path) -> None:
    _book(
        tmp_path / "v1.xlsx",
        {"Q1": {"A1": "Units", "B2": 40, "B3": "=B2*2", "C1": "old"}, "Gone": {"A1": 1}},
    )
    _book(
        tmp_path / "v2.xlsx",
        {"Q1": {"A1": "Units", "B2": 45, "B3": "=B2*3", "D4": "new"}, "Q2": {"A1": 2}},
    )

    result = _compare(tmp_path, "v1.xlsx", "v2.xlsx")

    assert result["changes"] == [
        {"change": "removed", "where": {"sheet": "Q1", "cell": "C1"}, "before": "old"},
        {
            "change": "changed",
            "where": {"sheet": "Q1", "cell": "B2"},
            "before": "40",
            "after": "45",
        },
        {
            "change": "changed",
            "where": {"sheet": "Q1", "cell": "B3"},
            "before": "=B2*2",
            "after": "=B2*3",
        },
        {"change": "added", "where": {"sheet": "Q1", "cell": "D4"}, "after": "new"},
        {"change": "added", "where": {"sheet": "Q2"}},
        {"change": "removed", "where": {"sheet": "Gone"}},
    ]
    assert (result["added"], result["removed"], result["changed"]) == (2, 2, 2)


def test_a_number_that_became_text_is_a_change(tmp_path: Path) -> None:
    _book(tmp_path / "a.xlsx", {"S": {"A1": 100, "A2": "=1+1", "A3": True}})
    _book(tmp_path / "b.xlsx", {"S": {"A1": "100", "A2": "=1+1", "A3": 1}})

    assert _compare(tmp_path, "a.xlsx", "b.xlsx")["changes"] == [
        {
            "change": "changed",
            "where": {"sheet": "S", "cell": "A1"},
            "before": "100",
            "after": '"100"',
        },
        {
            "change": "changed",
            "where": {"sheet": "S", "cell": "A3"},
            "before": "True",
            "after": "1",
        },
    ]


def test_a_far_off_cell_fills_in_no_empty_ones(tmp_path: Path) -> None:
    _book(tmp_path / "a.xlsx", {"S": {"A1": 1, "J100": 2}})
    _book(tmp_path / "b.xlsx", {"S": {"A1": 1, "J100": 3}})
    sheet = load_workbook(tmp_path / "a.xlsx")["S"]

    assert list(_compare_documents._cells(sheet).values()) == [("n", 1), ("n", 2)]
    assert len(sheet._cells) == 2
    assert _compare(tmp_path, "a.xlsx", "b.xlsx")["changed"] == 1


def _deck(path: Path, slides: list[list[str]]) -> None:
    deck = Presentation()
    for lines in slides:
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(3)).text_frame
        box.text = lines[0]
        for line in lines[1:]:
            box.add_paragraph().text = line
    deck.save(str(path))


def test_powerpoint_an_inserted_slide_is_one_change_and_an_edit_shows_its_lines(
    tmp_path: Path,
) -> None:
    title = ["Plan for 2027", "Grow sales", "Hire two engineers"]
    _deck(tmp_path / "v1.pptx", [title, ["Budget", "Total: 1.2M"], ["Thanks"]])
    _deck(
        tmp_path / "v2.pptx",
        [title, ["Timeline", "Q1 kickoff", "Q3 launch"], ["Budget", "Total: 1.5M"], ["Thanks"]],
    )

    result = _compare(tmp_path, "v1.pptx", "v2.pptx")

    assert result["changes"] == [
        {"change": "added", "where": {"slide": 2}, "after": "Timeline\nQ1 kickoff\nQ3 launch"},
        {
            "change": "changed",
            "where": {"slide": 3},
            "before": "Total: 1.2M",
            "after": "Total: 1.5M",
        },
    ]


def test_a_slide_s_moved_or_repeated_line_still_shows(tmp_path: Path) -> None:
    _deck(tmp_path / "a.pptx", [["Plan", "Approve budget", "Hire staff"], ["Go", "Yes"]])
    _deck(tmp_path / "b.pptx", [["Plan", "Hire staff", "Approve budget"], ["Go", "Yes", "Yes"]])

    assert _compare(tmp_path, "a.pptx", "b.pptx")["changes"] == [
        {
            "change": "changed",
            "where": {"slide": 1},
            "moved": True,
            "before": "Hire staff",
            "after": "Hire staff",
        },
        {"change": "changed", "where": {"slide": 2}, "after": "Yes"},
    ]


def test_past_sixty_changes_the_rest_are_counted(tmp_path: Path) -> None:
    _book(tmp_path / "a.xlsx", {"S": {f"A{n}": n for n in range(1, 71)}})
    _book(tmp_path / "b.xlsx", {"S": {f"A{n}": n + 1 for n in range(1, 71)}})

    result = _compare(tmp_path, "a.xlsx", "b.xlsx")

    assert len(result["changes"]) == 60 and result["changes_not_listed"] == 10
    assert result["changed"] == 70


def test_two_kinds_of_file_or_a_missing_one_are_refused(tmp_path: Path) -> None:
    _book(tmp_path / "a.xlsx", {"S": {"A1": 1}})
    _word(tmp_path / "b.docx", ["x"], [["y"]])

    with pytest.raises(ValueError, match="two Word, two Excel or two PowerPoint"):
        _compare(tmp_path, "a.xlsx", "b.docx")
    with pytest.raises(ValueError, match="No such file: gone.xlsx"):
        _compare(tmp_path, "a.xlsx", "gone.xlsx")


def test_it_is_a_read_only_document_tool(tmp_path: Path) -> None:
    tools = {t.__name__: t for t in build_convert_tools(tmp_path, state_dir=None)}

    assert get_tool_metadata(tools["CompareDocuments"]).risk_category == "READ"


def _formulas(path: Path, number: int = 1, end: str = "C5", formula: str = "=A1:A4*2") -> Path:
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet["A1"], sheet["B1"] = number, "=A1"
    sheet["C2"] = ArrayFormula(f"C2:{end}", formula)
    sheet["E2"] = DataTableFormula(f"E2:{end.replace('C', 'E')}", r1="A1")
    book.save(path)
    return path


def test_a_formula_that_fills_a_range_changes_only_with_its_text_or_range(tmp_path: Path) -> None:
    first = _formulas(tmp_path / "a.xlsx")
    assert _compare_documents.compare_files(first, first)["changes"] == []

    second = _formulas(tmp_path / "b.xlsx", number=3)
    (change,) = _compare_documents.compare_files(first, second)["changes"]
    assert change["where"]["cell"] == "A1"

    third = _formulas(tmp_path / "c.xlsx", end="C6", formula="=A1:A5*3")
    changes = _compare_documents.compare_files(first, third)["changes"]
    assert [c["where"]["cell"] for c in changes] == ["C2", "E2"]
    assert changes[0]["before"] == "{=A1:A4*2} in C2:C5"
    assert changes[0]["after"] == "{=A1:A5*3} in C2:C6"
    assert "object at" not in str(changes)


def test_a_formula_is_compared_as_written_not_as_a_stored_text(tmp_path: Path) -> None:
    _book(tmp_path / "a.xlsx", {"Stock": {"A1": '="_x0041_"'}})
    _book(tmp_path / "b.xlsx", {"Stock": {"A1": '="A"'}})
    (change,) = _compare(tmp_path, "a.xlsx", "b.xlsx")["changes"]
    assert (change["before"], change["after"]) == ('="_x0041_"', '="A"')


def test_a_text_that_begins_like_a_formula_is_still_a_stored_text(tmp_path: Path) -> None:
    for name, text in (("a.xlsx", "=_x0041_"), ("b.xlsx", "=B")):
        book = Workbook()
        book.active["A1"] = text
        book.active["A1"].data_type = "s"
        book.save(tmp_path / name)
    (change,) = _compare(tmp_path, "a.xlsx", "b.xlsx")["changes"]
    assert (change["before"], change["after"]) == ("=A", "=B")


@pytest.mark.parametrize("where", [0, 1, 2])
def test_a_chart_sheet_is_named_and_the_others_are_compared(tmp_path: Path, where: int) -> None:
    from openpyxl.chart import BarChart, Reference

    from coscribe.tools.office.xlsx.toolkit import SpreadsheetToolkit

    def book(path: Path, number: int) -> Path:
        made = Workbook()
        sales = made.active
        assert sales is not None
        sales.title, sales["A1"] = "Sales", 42
        made.create_sheet("Archive")["B2"] = number
        chart = BarChart()
        chart.add_data(Reference(sales, min_col=1, min_row=1))
        made.create_chartsheet("Revenue", where).add_chart(chart)
        made.save(path)
        return path

    before, after = book(tmp_path / "a.xlsx", 150), book(tmp_path / "b.xlsx", 175)
    result = _compare_documents.compare_files(before, after)
    assert result["not_compared"] == ["chart sheet Revenue"]
    assert result["changes"] == [
        {
            "change": "changed", "where": {"sheet": "Archive", "cell": "B2"},
            "before": "150", "after": "175",
        }
    ]  # fmt: skip

    plain = load_workbook(before)
    del plain["Revenue"]
    plain.create_sheet("Revenue")["A1"] = 1
    plain.save(tmp_path / "c.xlsx")
    changes = _compare_documents.compare_files(before, tmp_path / "c.xlsx")["changes"]
    assert [(c["change"], c["where"]) for c in changes] == [
        ("added", {"sheet": "Revenue"}), ("removed", {"sheet": "Revenue"}),
    ]  # fmt: skip

    read = SpreadsheetToolkit(tmp_path).read_xlsx
    whole = read("a.xlsx")
    assert "| 42 |" in whole and "| 150 |" in whole
    order = [name for name in load_workbook(before).sheetnames if f"## {name}" in whole]
    assert len(order) == 3
    assert "chart sheet" in read("a.xlsx", "Revenue")


def test_an_empty_text_is_not_an_absent_cell(tmp_path: Path) -> None:
    from openpyxl.cell.rich_text import CellRichText

    for name, value in (("a.xlsx", ""), ("b.xlsx", None), ("c.xlsx", "x")):
        book = Workbook()
        sheet = book.active
        assert sheet is not None
        sheet["A1"] = 1
        if value is not None:
            sheet["B2"] = CellRichText([value])
        book.save(tmp_path / name)

    where = {"sheet": "Sheet", "cell": "B2"}
    assert _compare(tmp_path, "a.xlsx", "b.xlsx")["changes"] == [
        {"change": "removed", "where": where, "before": '""'}
    ]
    assert _compare(tmp_path, "b.xlsx", "a.xlsx")["changes"] == [
        {"change": "added", "where": where, "after": '""'}
    ]
    assert _compare(tmp_path, "a.xlsx", "c.xlsx")["changed"] == 1
    assert _compare(tmp_path, "a.xlsx", "a.xlsx")["changes"] == []


def test_nothing_opens_a_workbook_past_the_one_reader() -> None:
    root = Path(__file__).parents[1] / "src"
    found = [
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if "import load_workbook" in path.read_text(encoding="utf-8")
    ]
    assert found == []
