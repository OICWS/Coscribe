"""A page's polygon that is a diamond, an upright triangle or an upright rectangle becomes that
PowerPoint shape, not a freeform.

A flowchart's decision box drawn as `<polygon points="...">` came out as a custom geometry:
it looks right, but PowerPoint (and anything that reads the deck) sees a freeform rather
than a diamond, and resizing it means editing points. The emitter already writes a preset
for an element that names one (`data-pptx-prst`), so this only names it when the points are
that preset's outline within a pixel.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from ...._native_svg.svg_to_pptx.drawingml import elements, paths
from ...._native_svg.svg_to_pptx.drawingml.context import ConvertContext, ShapeResult

_TOLERANCE = 1.0


def _near(a: float, b: float) -> bool:
    return abs(a - b) <= _TOLERANCE


def preset_of(points: list[tuple[float, float]]) -> str | None:
    """The preset whose outline the points trace, in any order and either direction."""
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    if right - left <= 2 * _TOLERANCE or bottom - top <= 2 * _TOLERANCE:
        return None
    mid_x, mid_y = (left + right) / 2, (top + bottom) / 2
    if len(points) == 4:
        corners = {(left, top), (right, top), (right, bottom), (left, bottom)}
        if all(any(_near(x, cx) and _near(y, cy) for cx, cy in corners) for x, y in points):
            return "rect"
        tips = {(mid_x, top), (right, mid_y), (mid_x, bottom), (left, mid_y)}
        if (
            all(any(_near(x, tx) and _near(y, ty) for tx, ty in tips) for x, y in points)
            and len({(round(x), round(y)) for x, y in points}) == 4
        ):
            return "diamond"
    if len(points) == 3:
        apex = [p for p in points if _near(p[1], top)]
        base = [p for p in points if _near(p[1], bottom)]
        if (
            len(apex) == 1
            and len(base) == 2
            and _near(apex[0][0], mid_x)
            and {_near(x, left) or _near(x, right) for x, _ in base} == {True}
            and not _near(base[0][0], base[1][0])
        ):
            return "triangle"
    return None


def convert_polygon(elem: ET.Element, ctx: ConvertContext) -> ShapeResult | None:
    if elem.get("data-pptx-prst") is None and not elem.get("transform"):
        try:
            points = paths.parse_svg_points(elem.get("points", ""), min_points=3)
        except ValueError:
            points = []
        preset = preset_of([(float(x), float(y)) for x, y in points]) if points else None
        if preset is not None:
            # Named on the element itself, which the emitter may look up by identity, and taken
            # off again so the page source stays as the model wrote it.
            elem.set("data-pptx-prst", preset)
            try:
                return elements.convert_polygon(elem, ctx)
            finally:
                del elem.attrib["data-pptx-prst"]
    return elements.convert_polygon(elem, ctx)
