"""What the readers of a slide find: native charts, and text wherever a slide holds it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml import parse_xml
from pptx.util import Inches

from coscribe.tools import build_file_tools, build_presentation_tools
from coscribe.tools._compare_documents import compare_files
from coscribe.tools.office.pptx.engine.source_text import source_text
from coscribe.tools.office.pptx.qa import leftover_placeholder_warnings

_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"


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


def _with_chart(
    path: Path, change: Callable[[Any], None], categories: list[Any], *values: tuple[Any, ...]
) -> None:
    """A slide with a text and one chart, its stored XML changed, and a second plain slide."""
    deck = Presentation()
    data = CategoryChartData()
    data.categories = categories
    for number, row in enumerate(values, 1):
        data.add_series(f"S{number}", row)
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Beside the chart"
    frame = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, 0, Inches(2), Inches(6), Inches(4), data
    )
    change(frame.chart._chartSpace)
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = "Second"
    deck.save(str(path))


def _drop_points(tag: str, first: int) -> Callable[[Any], None]:
    def change(root: Any) -> None:
        for point in root.xpath(f".//c:{tag}//c:pt"):
            if int(point.get("idx")) >= first:
                point.getparent().remove(point)

    return change


def _set_value(root: Any) -> None:
    root.xpath(".//c:ser[1]/c:val//c:pt[2]/c:v")[0].text = "#N/A"


def _title_from_a_cell(text: str) -> Callable[[Any], None]:
    def change(root: Any) -> None:
        for old in root.xpath("c:chart/c:title | c:chart/c:autoTitleDeleted"):
            old.getparent().remove(old)
        root.find(f"{{{_C}}}chart").insert(
            0,
            parse_xml(
                f'<c:title xmlns:c="{_C}"><c:tx><c:strRef><c:f>Sheet1!$E$1</c:f><c:strCache>'
                f'<c:ptCount val="1"/><c:pt idx="0"><c:v>{text}</c:v></c:pt></c:strCache>'
                "</c:strRef></c:tx></c:title>"
            ),
        )

    return change


def _no_change(root: Any) -> None:
    pass


@pytest.mark.parametrize(
    ("change", "categories", "values", "expected"),
    [
        (_title_from_a_cell("Sales by region"), ["A"], [(1,)], ["clustered: Sales by region]"]),
        (_set_value, ["A", "B"], [(1, 2), (3, 4)], ["S1: A 1, B #N/A", "S2: A 3, B 4"]),
        (_drop_points("cat", 2), ["A", "B", "C"], [(7, 18, 42)], ["A 7, B 18, (no label) 42"]),
        (_drop_points("cat", 0), ["A", "B"], [(7, -18)], ["(no label) 7, (no label) -18"]),
        (
            _no_change,
            [date(2026, 3, 17), date(2026, 4, 2)],
            [(12, 17)],
            ["S1: 2026-03-17 12, 2026-04-02 17"],
        ),
        (_no_change, [46098.0, 46114.5], [(12, 17)], ["S1: 46098 12, 46114.5 17"]),
    ],
    ids=["cell-title", "error-point", "fewer-labels", "no-labels", "dates", "plain-numbers"],
)
def test_a_chart_is_read_as_it_is_stored(
    tmp_path: Path, change: Any, categories: list[Any], values: list[Any], expected: list[str]
) -> None:
    path = tmp_path / "chart.pptx"
    _with_chart(path, change, categories, *values)
    shown = _read(path, 1)
    assert "Beside the chart" in shown and all(text in shown for text in expected), shown
    assert "Second" in _read(path, 2)


def test_each_label_of_a_chart_names_its_upper_levels(tmp_path: Path) -> None:
    path = tmp_path / "levels.pptx"
    deck = Presentation()
    data = CategoryChartData()
    for region in ("East", "West"):
        category = data.add_category(region)
        category.add_sub_category("Retail")
        category.add_sub_category("Service")
    data.add_series("Sales", (12, 93, 24, 80))
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(6), Inches(4), data)
    deck.save(str(path))
    assert (
        "Sales: East / Retail 12, East / Service 93, West / Retail 24, West / Service 80"
        in _read(path, 1)
    )


def test_a_part_that_cannot_be_read_is_named_and_the_rest_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "damaged.pptx"

    def lose_the_plot(root: Any) -> None:
        root.xpath(".//c:order")[0].set("val", "none")

    _with_chart(path, lose_the_plot, ["A"], (1,))
    shown = _read(path, 1)
    assert "Beside the chart" in shown and "[chart 'Chart 2' could not be read" in shown
    grep = next(t for t in build_file_tools(tmp_path) if t.__name__ == "Grep")
    found = grep(query="Beside the chart")
    assert found["partly_searched"] == [path.name] and len(found["matches"]) == 1
    compared = compare_files(path, path)
    assert compared["changes"] == [] and "before, slide 1" in compared["not_compared"][0]


def _everywhere(path: Path, words: str) -> None:
    """The same words in each place of a slide that holds text, one place to a slide."""
    deck = Presentation()
    slides = [deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(7)]
    box = (Inches(1), Inches(1), Inches(4), Inches(1))
    slides[0].shapes.add_textbox(*box).text_frame.text = words
    group = slides[1].shapes.add_group_shape()
    group.shapes.add_textbox(*box).text_frame.text = words
    inner = slides[2].shapes.add_group_shape().shapes.add_group_shape()
    inner.shapes.add_textbox(*box).text_frame.text = words
    slides[3].shapes.add_table(1, 1, *box).table.cell(0, 0).text = words
    data = CategoryChartData()
    data.categories = ["A"]
    data.add_series("S", (1,))
    chart = slides[4].shapes.add_chart(XL_CHART_TYPE.LINE, *box, data).chart
    _title_from_a_cell(words)(chart._chartSpace)
    newer = etree.fromstring(
        '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/'
        '2006" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><mc:Choice '
        'xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" Requires="a14">'
        '<p:sp><p:nvSpPr><p:cNvPr id="9" name="Newer"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
        f"<p:txBody><a:bodyPr/><a:p><a:r><a:t>{words}</a:t></a:r></a:p></p:txBody></p:sp>"
        "</mc:Choice></mc:AlternateContent>"
    )
    slides[5].shapes._spTree.append(newer)
    slides[6].notes_slide.notes_text_frame.text = words
    deck.save(str(path))


def test_every_reader_finds_text_in_the_same_places(tmp_path: Path) -> None:
    old, new = tmp_path / "old.pptx", tmp_path / "new.pptx"
    _everywhere(old, "TODO Planned deliveries")
    _everywhere(new, "Rejected approvals")
    grep = next(t for t in build_file_tools(tmp_path) if t.__name__ == "Grep")

    assert all("TODO Planned" in _read(old, slide) for slide in range(1, 8))
    found = [m["slide"] for m in grep(query="Planned deliveries")["matches"]]
    assert found == [1, 2, 3, 4, 5, 6, 7]
    changes = compare_files(old, new)["changes"]
    assert {change["where"]["slide"] for change in changes} == {1, 2, 3, 4, 5, 6, 7}
    assert compare_files(old, old)["changes"] == []
    assert source_text(old).count("TODO Planned") == 7
    # Speaker notes are not shown, so a note to oneself there is no leftover on a slide.
    left = leftover_placeholder_warnings(Presentation(str(old)))
    assert [warning["slide"] for warning in left] == [1, 2, 3, 4, 5, 6]
    assert leftover_placeholder_warnings(Presentation(str(new))) == []
