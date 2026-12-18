"""Read native PowerPoint chart data through the registered Read tool."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from coscribe.tools import build_file_tools, build_presentation_tools


def _read(path: Path, slide: int) -> str:
    tools = build_file_tools(path.parent, office_tools=build_presentation_tools(path.parent))
    read = next(tool for tool in tools if tool.__name__ == "Read")
    before = sha256(path.read_bytes()).digest()
    result = read(path=path.name, slide=slide)
    assert sha256(path.read_bytes()).digest() == before
    return result


def test_read_chart_readback_controls(tmp_path: Path) -> None:
    path = tmp_path / "chart-readback-controls.pptx"
    deck = Presentation()
    box = (Inches(1), Inches(1), Inches(7), Inches(4))
    orders = CategoryChartData()
    orders.categories = ["April", "May", "June"]
    orders.add_series("Orders", (4, 7, 9))
    first = deck.slides.add_slide(deck.slide_layouts[6])
    column = first.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *box, orders)
    column.chart.chart_title.text_frame.text = "Monthly orders"

    data = XyChartData()
    alpha = data.add_series("Alpha")
    beta = data.add_series("Beta")
    for x, y in ((2, 11), (4, 21), (8, None)):
        alpha.add_data_point(x, y)
    for x, y in ((3, 12), (5, 22), (9, 42)):
        beta.add_data_point(x, y)
    second = deck.slides.add_slide(deck.slide_layouts[6])
    scatter = second.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, *box, data)
    scatter.chart.chart_title.text_frame.text = "Per-series XY"
    deck.save(str(path))

    assert "Orders: April 4, May 7, June 9" in _read(path, 1)
    result = _read(path, 2)
    assert "[chart xy_scatter: Per-series XY]" in result
    assert "Alpha: (2, 11), (4, 21), (8, -)" in result
    assert "Beta: (3, 12), (5, 22), (9, 42)" in result


def test_read_sparse_y_keeps_the_next_point_and_real_zero(tmp_path: Path) -> None:
    path = tmp_path / "sparse.pptx"
    deck = Presentation()
    data = XyChartData()
    series = data.add_series("Sparse")
    for x, y in ((1, 5), (2, None), (3, 17), (4, 0)):
        series.add_data_point(x, y)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, 0, 0, Inches(6), Inches(4), data)
    deck.save(str(path))

    assert "Sparse: (1, 5), (2, -), (3, 17), (4, 0)" in _read(path, 1)


def test_read_reports_an_uncached_reference(tmp_path: Path) -> None:
    path = tmp_path / "uncached.pptx"
    deck = Presentation()
    data = XyChartData()
    data.add_series("Remote").add_data_point(2, 11)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    chart = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, 0, 0, Inches(6), Inches(4), data)
    cache = chart.chart.series[0]._element.xpath("./c:yVal/c:numRef/c:numCache")[0]
    cache.getparent().remove(cache)
    deck.save(str(path))

    assert "Remote: [unsupported chart data]" in _read(path, 1)
