"""A pipe table supplies series names, not distinct native Excel series IDs."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from lxml import etree
from openpyxl import load_workbook

from coscribe.tools._docx_chart import _chart_xml, add_chart_paragraph
from coscribe.tools.office.document_tools import build_document_tools

_C = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}
_OLD = "word/charts/chart1.xml"
_BOOK = "word/embeddings/Microsoft_Excel_Sheet1.xlsx"


def _tools(root):
    return {t.__name__: t for t in build_document_tools(root)}


def _data(left: str, right: str, category: str = "Region") -> str:
    return f"| {category} | {left} | {right} |\n| North | 10 | 50 |\n| South | 20 | 60 |"


def _records(chart: bytes):
    xml = etree.fromstring(chart)
    return [
        (
            series.xpath("string(c:idx/@val)", namespaces=_C),
            series.xpath("string(c:tx//c:pt/c:v)", namespaces=_C),
            series.xpath("c:cat//c:pt/c:v/text()", namespaces=_C),
            [float(v) for v in series.xpath("c:val//c:pt/c:v/text()", namespaces=_C)],
        )
        for series in xml.xpath("//c:ser", namespaces=_C)
    ]


def _original(path: Path) -> None:
    # A native chart can display equal labels because its series also have IDs.
    document = Document()
    document.add_paragraph("Financial report")
    add_chart_paragraph(document, "bar", ["Jan"], {"Prior": [7], "Later": [9]}, "", 900000, 900000)
    chart = document.part.part_related_by(RT.CHART)
    root = etree.fromstring(chart.blob)
    for value in root.xpath("//c:ser/c:tx//c:pt/c:v", namespaces=_C):
        value.text = "Sales"
    chart._blob = etree.tostring(root)
    book_part = chart.part_related_by(RT.PACKAGE)
    sheet = load_workbook(BytesIO(book_part.blob))
    sheet.active["B1"] = sheet.active["C1"] = "Sales"
    data = BytesIO()
    sheet.save(data)
    book_part._blob = data.getvalue()
    document.save(path)


@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
def test_duplicate_named_input_series_refused_before_any_word_edit(tmp_path, kind):
    path = tmp_path / "report.docx"
    _original(path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="distinct.*series"):
        _tools(tmp_path)["AddDocumentChart"](
            path=path.name, chart_type=kind, data=_data("Revenue", "Revenue")
        )
    assert path.read_bytes() == original


def test_distinct_series_stay_with_their_categories_and_existing_chart_is_untouched(tmp_path):
    path = tmp_path / "report.docx"
    _original(path)
    with ZipFile(path) as old:
        original = {name: old.read(name) for name in (_OLD, _BOOK)}
    assert _records(original[_OLD]) == [("0", "Sales", ["Jan"], [7]), ("1", "Sales", ["Jan"], [9])]
    _tools(tmp_path)["AddDocumentChart"](
        path=path.name, chart_type="bar", data=_data("Revenue", "Forecast", category="Revenue")
    )
    with ZipFile(path) as new:
        assert {name: new.read(name) for name in original} == original
        assert _records(new.read("word/charts/chart2.xml")) == [
            ("0", "Revenue", ["North", "South"], [10, 20]),
            ("1", "Forecast", ["North", "South"], [50, 60]),
        ]
        workbook = load_workbook(BytesIO(new.read("word/embeddings/Microsoft_Excel_Sheet2.xlsx")))
        assert list(workbook.active.values) == [
            (None, "Revenue", "Forecast"),
            ("North", 10, 50),
            ("South", 20, 60),
        ]


@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
def test_a_negative_bar_keeps_the_colour_of_its_series(kind: str) -> None:
    # Bug 389: with the element left out, Word fills the bar white.
    series = {"Change": [10.0, -20.0]}
    for colors in ((), ("4472C4",)):
        xml, _book = _chart_xml(kind, ["North", "South"], series, "", colors=colors)
        [found] = etree.fromstring(xml).xpath("//c:ser", namespaces=_C)
        tags = [etree.QName(child).localname for child in found]
        assert ("invertIfNegative" in tags) == (kind == "bar")
        if kind == "bar":
            before = ["idx", "order", "tx", *(["spPr"] if colors else [])]
            assert tags[: len(before) + 1] == [*before, "invertIfNegative"]
            assert found.xpath("string(c:invertIfNegative/@val)", namespaces=_C) == "0"


@pytest.mark.parametrize("kind", ["bar", "line"])
def test_category_names_stand_clear_of_negative_bars(kind):
    # Bug 397: next to the axis, they stand on the bars.
    chart = etree.fromstring(_chart_xml(kind, ["North", "South"], {"Change": [3, -2]}, "")[0])
    assert chart.xpath("//c:catAx/c:tickLblPos/@val", namespaces=_C) == ["low"]
