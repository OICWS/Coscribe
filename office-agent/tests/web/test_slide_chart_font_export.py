"""The basic-fonts download includes chart labels as well as slide text."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from .helpers import FakeToolCallingChatModel, _client_lg


def test_basic_fonts_download_covers_chart_text_without_changing_chart_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    path = workspace / "sales.pptx"
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    heading = slide.shapes.add_textbox(Inches(1), Inches(0.5), Inches(5), Inches(1))
    heading.text = "Quarterly sales"
    heading.text_frame.paragraphs[0].runs[0].font.name = "Company Sans"
    data = CategoryChartData()
    data.categories = ["North", "South"]
    data.add_series("Revenue", (12, 31))
    chart = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), data
    ).chart
    chart.category_axis.tick_labels.font.name = "Company Sans"
    chart.has_title = True
    paragraph = chart.chart_title.text_frame.paragraphs[0]
    for label, face in [("Sales", "Company Serif"), (" by region", "Arial")]:
        run = paragraph.add_run()
        run.text, run.font.name = label, face
    doc.save(str(path))
    original = path.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.get(
            "/api/threads/t_review/slides/export",
            params={"path": path.name, "format": "pptx-basic"},
        )
    assert response.status_code == 200 and path.read_bytes() == original
    downloaded = Presentation(BytesIO(response.content))
    assert downloaded.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.name == "Arial"
    actual_chart = downloaded.slides[0].shapes[1].chart
    assert [r.text for r in actual_chart.chart_title.text_frame.paragraphs[0].runs] == [
        "Sales",
        " by region",
    ]
    assert actual_chart.category_axis.tick_labels.font.name == "Arial"
    assert tuple(actual_chart.series[0].values) == (12, 31)
    assert [r.font.name for r in actual_chart.chart_title.text_frame.paragraphs[0].runs] == [
        "Times New Roman",
        "Arial",
    ]
    # Apart from the requested faces, the chart XML and linked workbook are preserved.
    with ZipFile(BytesIO(original)) as before, ZipFile(BytesIO(response.content)) as after:
        chart_part = "ppt/charts/chart1.xml"
        expected = etree.fromstring(before.read(chart_part))
        faces = {"Company Sans": "Arial", "Company Serif": "Times New Roman"}
        for el in expected.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}latin"):
            if el.get("typeface") in faces:
                el.set("typeface", faces[el.get("typeface")])
        assert etree.tostring(expected, method="c14n") == etree.tostring(
            etree.fromstring(after.read(chart_part)), method="c14n"
        )
        for name in before.namelist():
            if name.startswith(("ppt/embeddings/", "ppt/charts/_rels/")):
                assert after.read(name) == before.read(name)
