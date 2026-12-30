"""Read reads every format: the Word, Excel, PowerPoint and PDF readers folded into it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from coscribe.tools import (
    build_document_tools,
    build_file_tools,
    build_presentation_tools,
    build_spreadsheet_tools,
)

_FOLDED = {"ReadDocument", "ReadSpreadsheet", "ReadPresentation", "ReadPdf"}


def _office(root: Path) -> list[Callable[..., Any]]:
    return (
        build_document_tools(root) + build_spreadsheet_tools(root) + build_presentation_tools(root)
    )


def _tools(root: Path) -> dict[str, Callable[..., Any]]:
    return {tool.__name__: tool for tool in build_file_tools(root, office_tools=_office(root))}


def _read(root: Path) -> Callable[..., str]:
    return _tools(root)["Read"]


def test_the_format_readers_leave_the_list_after_the_file_tools(tmp_path: Path) -> None:
    office = _office(tmp_path)
    names = [tool.__name__ for tool in build_file_tools(tmp_path, office_tools=office)]
    files = [tool.__name__ for tool in build_file_tools(tmp_path)]

    assert names.count("Read") == 1
    assert not _FOLDED & set(names)
    expected = files + [tool.__name__ for tool in office if tool.__name__ not in _FOLDED]
    assert names == expected


def test_read_shows_a_word_document_as_markdown_and_its_structure(tmp_path: Path) -> None:
    from docx import Document

    document = Document()
    document.add_heading("Quarterly report", level=1)
    document.add_paragraph("Revenue grew by a third.")
    document.save(str(tmp_path / "report.docx"))
    read = _read(tmp_path)

    assert "# Quarterly report" in read(path="report.docx")
    assert "Heading 1" in read(path="report.docx", view="structure")


def test_read_shows_one_sheet_of_a_workbook(tmp_path: Path) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    workbook.active.title = "Sales"
    workbook.active.append(["Region", "Total"])
    workbook.active.append(["North", 42])
    workbook.create_sheet("Costs").append(["Rent", 7])
    workbook.save(str(tmp_path / "book.xlsx"))
    read = _read(tmp_path)

    one = read(path="book.xlsx", sheet="Costs")
    assert "Rent" in one and "North" not in one
    assert "## Sales" in read(path="book.xlsx")
    workbook.save(str(tmp_path / "macros.xlsm"))
    assert "Rent" in read(path="macros.xlsm", sheet="Costs"), "a macro workbook reads as one"


def test_read_shows_one_slide_of_a_deck(tmp_path: Path) -> None:
    from pptx import Presentation

    deck = Presentation()
    for title, line in (("Opening", "Welcome"), ("Results", "Revenue up")):
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        slide.shapes.title.text = title
        slide.placeholders[1].text = line
    deck.save(str(tmp_path / "deck.pptx"))
    read = _read(tmp_path)

    second = read(path="deck.pptx", slide=2)
    assert "Revenue up" in second and "Welcome" not in second


def test_read_shows_a_range_of_pdf_pages(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    tools["WritePdf"](path="notes.pdf", content="# Notes\n\nFirst page text.")

    assert "First page text." in tools["Read"](path="notes.pdf", start_page=1, end_page=1)


def test_read_still_reads_part_of_a_text_file(tmp_path: Path) -> None:
    (tmp_path / "log.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")

    assert _read(tmp_path)(path="log.txt", head=1, start_line=2) == "two\n"


@pytest.mark.parametrize(
    ("path", "argument"),
    [
        ("report.docx", {"slide": 2}),
        ("notes.pdf", {"head": 10}),
        ("book.xlsx", {"slide": 1}),
        ("book.xlsx", {"view": "structure"}),
        ("log.txt", {"sheet": "Sales"}),
        ("deck.pptx", {"start_page": 3}),
    ],
)
def test_an_argument_of_another_format_is_refused_by_name(
    tmp_path: Path, path: str, argument: dict[str, Any]
) -> None:
    (name,) = argument

    with pytest.raises(ValueError, match=f"{name} does not apply"):
        _read(tmp_path)(path=path, **argument)


def test_reading_a_workbook_lets_write_replace_it(tmp_path: Path) -> None:
    from openpyxl import Workbook

    Workbook().save(str(tmp_path / "book.xlsx"))
    tools = _tools(tmp_path)

    with pytest.raises(ValueError, match="before changing it"):
        tools["Write"](path="book.xlsx", content="a,b")
    tools["Read"](path="book.xlsx")
    tools["Write"](path="book.xlsx", content="a,b")


def test_excel_layout_counts_formulas_not_literal_text_starting_with_equals(tmp_path: Path) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Examples"
    sheet.append(["Instructions", "Calculations", "Price", "Other text"])
    sheet.append(["=SUM(B1:B5)", "=B4+1", 10, " =1+1"])
    sheet["A2"].data_type = sheet["B2"].data_type = "s"
    sheet.append(["中文", "=1+2", 12, "'=A1"])
    sheet.append(["=optional", "=3+4", 14])
    sheet["A4"].data_type = "s"
    sheet["C2"].number_format = "0.00"
    workbook.create_sheet("Archive")["A1"] = "untouched"
    path = tmp_path / "examples.xlsx"
    workbook.save(path)
    original = path.read_bytes()

    report = _read(tmp_path)(path=path.name, sheet="Examples")
    table, layout = report.split("Layout:", 1)
    assert "=SUM(B1:B5)" in table and "=B4+1" in table
    assert " =1+1" in table and "'=A1" in table and "D2:D3" not in layout
    assert "A2:A4" not in layout, "the instructions column contains only text"
    assert "B2:B4; 2 formulas, first B3 =1+2" in layout
    assert "C2:C4 format 0.00" in layout
    assert path.read_bytes() == original
