"""A chart and the Excel workbook backing it have independent names in a Word package."""

from io import BytesIO
from pathlib import Path
from posixpath import normpath
from zipfile import ZipFile

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from lxml import etree
from openpyxl import load_workbook

from coscribe.tools._docx_chart import add_chart_paragraph
from coscribe.tools.office.document_tools import build_document_tools


def _chart(number: int) -> str:
    return f"word/charts/chart{number}.xml"


def _book(number: int) -> str:
    return f"word/embeddings/Microsoft_Excel_Sheet{number}.xlsx"


def _existing(path: Path, chart_number: int, workbook_number: int) -> None:
    document = Document()
    document.add_paragraph("Annual report.")
    add_chart_paragraph(document, "bar", ["Jan"], {"Budget": [90]}, "Budget", 1800000, 1700000)
    chart = document.part.part_related_by(RT.CHART)
    chart.part_related_by(RT.PACKAGE).partname = PackURI("/" + _book(workbook_number))
    chart.partname = PackURI("/" + _chart(chart_number))
    document.save(path)


def _records(package: ZipFile, chart_path: str) -> tuple[str, str, float, str, float]:
    ns = {
        "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    chart = etree.fromstring(package.read(chart_path))
    rid = chart.xpath("string(c:externalData/@r:id)", namespaces=ns)
    parent, leaf = chart_path.rsplit("/", 1)
    rels = etree.fromstring(package.read(f"{parent}/_rels/{leaf}.rels"))
    target = next(r.get("Target") for r in rels if r.get("Id") == rid)
    book_path = normpath(f"{parent}/{target}")
    book = load_workbook(BytesIO(package.read(book_path)), read_only=True)
    sheet = book.active
    series = chart.xpath("string(.//c:ser/c:tx//c:pt/c:v)", namespaces=ns)
    cached = chart.xpath("string(.//c:ser/c:val//c:pt/c:v)", namespaces=ns)
    return book_path, series, float(cached), sheet["B1"].value, sheet["B2"].value


@pytest.mark.parametrize(("chart_no", "book_no"), [(2, 1), (1, 2), (1, 1)])
def test_adding_a_chart_preserves_the_original_chart_and_workbook(tmp_path, chart_no, book_no):
    path = tmp_path / "report.docx"
    _existing(path, chart_no, book_no)
    old_chart, old_book = _chart(chart_no), _book(book_no)
    with ZipFile(path) as before:
        originals = {
            p: before.read(p)
            for p in (old_chart, old_book, f"word/charts/_rels/chart{chart_no}.xml.rels")
        }
        assert _records(before, old_chart) == (old_book, "Budget", 90, "Budget", 90)

    tools = {t.__name__: t for t in build_document_tools(tmp_path)}
    tools["AddDocumentChart"](
        path=path.name, chart_type="bar", data="| Month | Actual |\n| Jan | 35 |", title="Actual"
    )
    with ZipFile(path) as after:
        names = after.namelist()
        assert len(names) == len(set(names))
        assert {p: after.read(p) for p in originals} == originals
        assert _records(after, old_chart) == (old_book, "Budget", 90, "Budget", 90)
        (new_chart,) = (p for p in names if p.startswith("word/charts/chart") and p != old_chart)
        new_book, *values = _records(after, new_chart)
        assert new_book != old_book
        assert values == ["Actual", 35, "Actual", 35]
    assert Document(path).paragraphs[0].text == "Annual report."
