"""A slide as text for the model: its title, text, tables, chart data and the pictures on it."""

from __future__ import annotations

from typing import Any

from .toolkit_helpers import leaf_shapes

_EMU_PER_PX = 9525


def render_slide(slide: Any, with_heading: bool = False) -> str:
    title_shape = slide.shapes.title
    title = title_shape.text if title_shape is not None else ""
    title_shape_id = title_shape.shape_id if title_shape is not None else None
    lines = []
    if with_heading:
        lines.append(f"## {title}")
    elif title:
        lines.append(title)
    for shape in leaf_shapes(slide.shapes):
        if title_shape_id is not None and shape.shape_id == title_shape_id:
            continue
        if shape.has_table:
            for row in shape.table.rows:
                lines.append("| " + " | ".join(cell.text for cell in row.cells) + " |")
        elif getattr(shape, "has_chart", False) and shape.has_chart:
            lines.extend(_chart_lines(shape))
        elif _is_picture(shape):
            # A redesign that only sees text drops the pictures without knowing they were there.
            width, height = (round(v / _EMU_PER_PX) for v in (shape.width, shape.height))
            lines.append(f"[picture {shape.name!r}, {shape.image.ext}, {width}x{height} px]")
        elif shape.has_text_frame:
            for paragraph in shape.text_frame.paragraphs:
                if paragraph.text:
                    lines.append(f"- {paragraph.text}")
    return "\n".join(lines)


_UNSUPPORTED = "[unsupported chart data]"


def _chart_lines(shape: Any) -> list[str]:
    from pptx.chart.plot import XyPlot

    chart = shape.chart
    title = chart.chart_title.text_frame.text if chart.has_title else ""
    try:
        kind = str(chart.chart_type).split(" ")[0].split(".")[-1].lower()
        plots = list(chart.plots)
    except (IndexError, NotImplementedError, ValueError):
        return [f"[chart{': ' + title if title else ''}]", f"  {_UNSUPPORTED}"]
    lines = [f"[chart {kind}{': ' + title if title else ''}]"]
    for plot in plots:
        if isinstance(plot, XyPlot):
            for series in plot.series:
                lines.append(f"  {series.name}: {_xy_values(series)}")
            continue
        categories = [str(c) for c in plot.categories]
        for series in plot.series:
            values = ", ".join(
                f"{c} {_plain(v)}" for c, v in zip(categories, series.values, strict=False)
            )
            lines.append(f"  {series.name}: {values or _UNSUPPORTED}")
    return lines


def _xy_values(series: Any) -> str:
    # Each axis has its own sparse point list. A blank cell can omit the entire pt.
    try:
        xs = _coordinates(series, "xVal")
        ys = _coordinates(series, "yVal")
    except ValueError:
        return _UNSUPPORTED
    if not xs or ys is None:
        return _UNSUPPORTED
    return ", ".join(
        f"({_plain(xs.get(i))}, {_plain(ys.get(i))})" for i in sorted(xs.keys() | ys.keys())
    )


def _coordinates(series: Any, axis: str) -> dict[int, float | None] | None:
    from pptx.oxml.ns import qn

    sources = series._element.xpath(f"./c:{axis}/c:numRef/c:numCache | ./c:{axis}/c:numLit")
    if not sources:
        return None
    points = {}
    for point in sources[0].findall(qn("c:pt")):
        value = point.findtext(qn("c:v"), "").strip()
        points[int(point.get("idx", ""))] = float(value) if value else None
    return points


def _is_picture(shape: Any) -> bool:
    try:
        return shape.image is not None
    except (AttributeError, ValueError):
        return False


def _plain(value: Any) -> str:
    if value is None:
        return "-"
    return str(int(value)) if float(value).is_integer() else str(value)
