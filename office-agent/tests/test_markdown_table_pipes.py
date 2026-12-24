"""Literal pipes in Markdown table cells must not shift later data."""

from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from pypdf import PdfReader

from coscribe.tools.office.docx.toolkit import docx_from_markdown
from coscribe.tools.office.markdown_blocks import parse_blocks
from coscribe.tools.office.pdf import PdfToolkit


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (r"| A\|B | 200 |", ["A|B", "200"]),
        (r"| A\|B\|C | 200 |", ["A|B|C", "200"]),
        (r"| `A\|B` | 200 |", ["`A|B`", "200"]),
        ("| A | B |", ["A", "B"]),
        ("| `A|B` | 200 |", ["`A", "B`", "200"]),
        ("| A || C |", ["A", "", "C"]),
        (r"| C:\files | 200 |", [r"C:\files", "200"]),
        (r"| A\\|B | 200 |", [r"A\|B", "200"]),
    ],
)
def test_table_delimiters(line: str, expected: list[str]) -> None:
    assert parse_blocks(line)[0].rows == [expected]


def _price_table() -> str:
    return "| Plan | Price |\n| --- | --- |\n" + r"| A\|B | 200 |" + "\n| Base | 100 |"


def test_exported_word_prices_stay_in_their_column() -> None:
    document = Document(BytesIO(docx_from_markdown(_price_table())))
    assert [[cell.text for cell in row.cells] for row in document.tables[0].rows] == [
        ["Plan", "Price"],
        ["A|B", "200"],
        ["Base", "100"],
    ]


def test_written_pdf_prices_stay_in_their_column(tmp_path: Path) -> None:
    PdfToolkit(tmp_path).write_pdf("prices.pdf", _price_table())
    page = PdfReader(tmp_path / "prices.pdf").pages[0]
    rows = [line.split() for line in page.extract_text(extraction_mode="layout").splitlines()]
    assert [row for row in rows if row] == [["Plan", "Price"], ["A|B", "200"], ["Base", "100"]]
