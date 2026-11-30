"""A page's polygon that is a diamond, an upright triangle or an upright rectangle becomes that
PowerPoint shape, and a polyline that is an elbow becomes an elbow connector, not a freeform.

A flowchart's decision box drawn as `<polygon points="...">` came out as a custom geometry:
it looks right, but PowerPoint (and anything that reads the deck) sees a freeform rather
than a diamond, and resizing it means editing points. The emitter already writes a preset
for an element that names one (`data-pptx-prst`), so this only names it when the points are
that preset's outline within a pixel.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from xml.etree import ElementTree as ET

from ...._native_svg.svg_to_pptx.drawingml import elements, paths
from ...._native_svg.svg_to_pptx.drawingml.context import ConvertContext, ShapeResult
from ...._native_svg.svg_to_pptx.drawingml.utils import px_to_emu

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


# An elbow drawn as one polyline is PowerPoint's elbow connector: bentConnector2 for one bend,
# bentConnector3 for two, so it stays a connector a person can drag and reads as one.
_ROTATIONS = (0, 90, 180, 270)


def _turns(points: list[tuple[float, float]]) -> list[str] | None:
    """The run of h/v segments, or None where a segment is slanted or two in a row align."""
    dirs: list[str] = []
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if _near(y0, y1) and not _near(x0, x1):
            d = "h"
        elif _near(x0, x1) and not _near(y0, y1):
            d = "v"
        else:
            return None
        if dirs and dirs[-1] == d:
            return None
        dirs.append(d)
    return dirs


def _placed(
    local: list[tuple[float, float]], w: float, h: float, turn: int, flips: tuple[bool, bool]
) -> list[tuple[float, float]]:
    """The preset's corners, flipped in its frame and turned about its centre, from the centre."""
    out = []
    for u, v in local:
        u = (w - u if flips[0] else u) - w / 2
        v = (h - v if flips[1] else v) - h / 2
        for _ in range(turn // 90):
            u, v = -v, u  # a quarter turn clockwise, y pointing down
        out.append((u, v))
    return out


@dataclass(frozen=True)
class Elbow:
    preset: str
    turn: int  # degrees clockwise
    flip_h: bool
    flip_v: bool
    adj: int | None  # bentConnector3's middle leg, in 1/100000 of the width
    frame: tuple[float, float, float, float]  # x, y, width, height before the turn
    reverse: bool  # drawn from the last point, so the arrowheads swap ends


def _fit(points: list[tuple[float, float]], turn: int, reverse: bool) -> Elbow | None:
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if turn % 180:
        w, h = h, w
    first = abs(points[1][0] - points[0][0]) + abs(points[1][1] - points[0][1])
    adj = None
    if len(points) == 3:
        local = [(0.0, 0.0), (w, 0.0), (w, h)]
    elif first <= w:
        adj = round(first / w * 100000)
        local = [(0.0, 0.0), (first, 0.0), (first, h), (w, h)]
    else:
        return None  # the middle leg lies past the end: a loop back, not this preset
    for flip_h, flip_v in ((False, False), (True, False), (False, True), (True, True)):
        placed = _placed(local, w, h, turn, (flip_h, flip_v))
        if all(
            _near(cx + u, x) and _near(cy + v, y)
            for (u, v), (x, y) in zip(placed, points, strict=True)
        ):
            if adj is None and flip_h:
                # The same L as bentConnector3 with its middle leg at the far end: LibreOffice
                # draws a bentConnector2 flipped across mirrored the wrong way.
                adj = 100000
            preset = "bentConnector2" if adj is None else "bentConnector3"
            frame = (cx - w / 2, cy - h / 2, w, h)
            return Elbow(preset, turn, flip_h, flip_v, adj, frame, reverse)
    return None


def elbow_of(points: list[tuple[float, float]]) -> Elbow | None:
    """The elbow connector that draws these corners, or None where it is no elbow.

    Flips place the preset's fixed path (right, then down) on an elbow, drawn from its other
    end where that avoids a turn: a reader that ignores the turn still sees the right frame.
    A turn is left for an elbow that starts and ends upright, as PowerPoint draws one.
    """
    if len(points) not in (3, 4) or _turns(points) is None:
        return None
    for turn in (0, 90, 180, 270):
        for reverse in (False, True):
            fitted = _fit(points[::-1] if reverse else points, turn, reverse)
            if fitted is not None:
                return fitted
    return None


_XFRM = re.compile(r"<a:xfrm[^>]*>.*?</a:xfrm>", re.S)
_ENDS = re.compile(r"(<a:)(head|tail)(?=End\b)")


def _path_points(d: str) -> list[tuple[float, float]]:
    """A path's corners when it is one run of straight segments (M then L/H/V), else none."""
    try:
        commands = paths.normalize_path_commands(
            paths.svg_path_to_absolute(paths.parse_svg_path(d))
        )
    except ValueError:
        return []
    if not commands or commands[0].cmd != "M":
        return []
    if any(c.cmd != "L" or len(c.args) != 2 for c in commands[1:]):
        return []
    return [(float(c.args[0]), float(c.args[1])) for c in commands]


def _as_elbow(
    elem: ET.Element,
    ctx: ConvertContext,
    points: list[tuple[float, float]],
    convert: Callable[[ET.Element, ConvertContext], ShapeResult | None],
) -> ShapeResult | None:
    elbow = None
    if (
        points
        and elem.get("data-pptx-prst") is None
        and not elem.get("transform")
        and not ctx.use_transform_matrix
        and abs(ctx.scale_x - ctx.scale_y) < 1e-9
    ):
        sx, sy, dx, dy = ctx.scale_x, ctx.scale_y, ctx.translate_x, ctx.translate_y
        elbow = elbow_of([(x * sx + dx, y * sy + dy) for x, y in points])
    if elbow is None:
        return convert(elem, ctx)
    left, top, width, height = elbow.frame
    marks = {"data-pptx-object": "connector", "data-pptx-prst": elbow.preset}
    if elbow.adj is not None:
        marks["data-pptx-av-adj1"] = f"val {elbow.adj}"
    elem.attrib.update(marks)
    try:
        result = convert(elem, ctx)
    finally:
        for name in marks:
            del elem.attrib[name]
    if result is None:
        return None
    attrs = "".join(
        f' {name}="{value}"'
        for name, value, on in (
            ("rot", elbow.turn * 60000, elbow.turn),
            ("flipH", 1, elbow.flip_h),
            ("flipV", 1, elbow.flip_v),
        )
        if on
    )
    xfrm = (
        f'<a:xfrm{attrs}><a:off x="{px_to_emu(left)}" y="{px_to_emu(top)}"/>'
        f'<a:ext cx="{max(px_to_emu(width), 1)}" cy="{max(px_to_emu(height), 1)}"/></a:xfrm>'
    )
    xml = _XFRM.sub(lambda _m: xfrm, result.xml, count=1)
    if elbow.reverse:
        xml = _ENDS.sub(lambda m: m.group(1) + ("tail" if m.group(2) == "head" else "head"), xml)
    return replace(result, xml=xml)


def convert_polyline(elem: ET.Element, ctx: ConvertContext) -> ShapeResult | None:
    try:
        points = paths.parse_svg_points(elem.get("points", ""), min_points=2)
    except ValueError:
        points = []
    corners = [(float(x), float(y)) for x, y in points]
    return _as_elbow(elem, ctx, corners, elements.convert_polyline)


def convert_path(elem: ET.Element, ctx: ConvertContext) -> ShapeResult | None:
    return _as_elbow(elem, ctx, _path_points(elem.get("d", "")), elements.convert_path)
