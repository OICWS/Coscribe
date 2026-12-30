"""A page's polygon that is a diamond, an upright triangle, an upright rectangle, an upright
five-pointed star or a flat-topped hexagon becomes that PowerPoint shape, a path that is a slice of
a ring or of a pie becomes a block arc or a pie, and a polyline that is an elbow becomes an elbow
connector, not a freeform.

A flowchart's decision box drawn as `<polygon points="...">` came out as a custom geometry:
it looks right, but PowerPoint (and anything that reads the deck) sees a freeform rather
than a diamond, and resizing it means editing points. The emitter already writes a preset
for an element that names one (`data-pptx-prst`), so this only names it when the points are
that preset's outline within a pixel.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any
from xml.etree import ElementTree as ET

from ._native_svg.svg_to_pptx.drawingml import elements, paths, utils
from ._native_svg.svg_to_pptx.drawingml.context import ConvertContext, ShapeResult
from ._native_svg.svg_to_pptx.drawingml.utils import px_to_emu

_TOLERANCE = 1.0


def _near(a: float, b: float) -> bool:
    return abs(a - b) <= _TOLERANCE


def _corners(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The outline's corners, without a first point that is repeated to close it."""
    closed = len(points) > 3 and all(
        _near(a, b) for a, b in zip(points[0], points[-1], strict=True)
    )
    return points[:-1] if closed else points


def _traces(
    points: list[tuple[float, float]], outline: list[tuple[float, float]], slack: float
) -> bool:
    """Whether the points go around the outline, from any corner and in either direction. The same
    corners in another order cross themselves, and are another shape."""
    count = len(outline)
    return len(points) == count and any(
        all(math.dist(points[i], outline[(first + way * i) % count]) <= slack for i in range(count))
        for first in range(count)
        for way in (1, -1)
    )


def preset_of(points: list[tuple[float, float]]) -> str | None:
    """The preset whose outline the points trace, from any corner and in either direction."""
    points = _corners(points)
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    if right - left <= 2 * _TOLERANCE or bottom - top <= 2 * _TOLERANCE:
        return None
    mid_x, mid_y = (left + right) / 2, (top + bottom) / 2
    if len(points) == 4:
        slack = _TOLERANCE * math.sqrt(2)
        if _traces(points, [(left, top), (right, top), (right, bottom), (left, bottom)], slack):
            return "rect"
        if _traces(points, [(mid_x, top), (right, mid_y), (mid_x, bottom), (left, mid_y)], slack):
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


def adjusted_preset_of(points: list[tuple[float, float]]) -> tuple[str, dict[str, int]] | None:
    """A preset with adjustments whose outline the points trace: a five-pointed star with its
    point up (its inner radius as `adj`) or a hexagon with flat top and bottom (its corner inset
    as `adj`)."""
    points = _corners(points)
    if len(points) == 10:
        adj = _star5(points)
        if adj is not None:
            return "star5", {"adj": adj}
    if len(points) == 6:
        adj = _hexagon(points)
        if adj is not None:
            return "hexagon", {"adj": adj}
    return None


# PowerPoint's star5 draws a regular star in any box with these default stretches (hf, vf), so
# only the inner radius (adj) is fitted. A page's star is usually computed with sines and rounded.
_STAR_SLACK = 0.03


def _star5(points: list[tuple[float, float]]) -> int | None:
    xs, ys = [x for x, _ in points], [y for _, y in points]
    left, top, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    if w <= 4 * _TOLERANCE or h <= 4 * _TOLERANCE:
        return None
    hc, hd2, wd2 = left + w / 2, h / 2, w / 2
    swd2, shd2 = wd2 * 1.05146, hd2 * 1.10557
    svc = top + hd2 * 1.10557
    slack = max(_TOLERANCE, _STAR_SLACK * max(w, h))
    # The inner corner between the two lower points: below the centre and nearest the middle.
    below = [p for p in points if p[1] > svc]
    if not below:
        return None
    inner = min(below, key=lambda p: abs(p[0] - hc))
    adj = round(50000 * (inner[1] - svc) / shd2)
    if not 0 < adj < 50000:
        return None
    iwd2, ihd2 = swd2 * adj / 50000, shd2 * adj / 50000
    a18, a54 = math.radians(18), math.radians(54)
    outline = [
        (hc, top),
        (hc + iwd2 * math.cos(a54), svc - ihd2 * math.sin(a54)),
        (hc + swd2 * math.cos(a18), svc - shd2 * math.sin(a18)),
        (hc + iwd2 * math.cos(a18), svc + ihd2 * math.sin(a18)),
        (hc + swd2 * math.cos(a54), svc + shd2 * math.sin(a54)),
        (hc, svc + ihd2),
        (hc - swd2 * math.cos(a54), svc + shd2 * math.sin(a54)),
        (hc - iwd2 * math.cos(a18), svc + ihd2 * math.sin(a18)),
        (hc - swd2 * math.cos(a18), svc - shd2 * math.sin(a18)),
        (hc - iwd2 * math.cos(a54), svc - ihd2 * math.sin(a54)),
    ]
    return adj if _traces(points, outline, slack) else None


def _hexagon(points: list[tuple[float, float]]) -> int | None:
    xs, ys = [x for x, _ in points], [y for _, y in points]
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    w, h = right - left, bottom - top
    if w <= 4 * _TOLERANCE or h <= 4 * _TOLERANCE:
        return None
    tops = sorted(x for x, y in points if _near(y, top))
    if len(tops) != 2:
        return None
    inset = ((tops[0] - left) + (right - tops[1])) / 2
    if inset <= _TOLERANCE:
        return None
    mid = (top + bottom) / 2
    outline = [
        (left, mid),
        (left + inset, top),
        (right - inset, top),
        (right, mid),
        (right - inset, bottom),
        (left + inset, bottom),
    ]
    if not _traces(points, outline, _TOLERANCE * 1.5):
        return None
    return round(inset / min(w, h) * 100000)


def convert_polygon(elem: ET.Element, ctx: ConvertContext) -> ShapeResult | None:
    if elem.get("data-pptx-prst") is None and not elem.get("transform"):
        try:
            points = paths.parse_svg_points(elem.get("points", ""), min_points=3)
        except ValueError:
            points = []
        corners = [(float(x), float(y)) for x, y in points]
        preset = preset_of(corners) if corners else None
        adjusted = adjusted_preset_of(corners) if corners and preset is None else None
        guides = {}
        if adjusted is not None:
            preset, guides = (
                adjusted[0],
                {f"data-pptx-av-{k}": f"val {v}" for k, v in adjusted[1].items()},
            )
        if preset is not None:
            # Named on the element itself, which the emitter may look up by identity, and taken
            # off again so the page source stays as the model wrote it.
            marks = {"data-pptx-prst": preset, **guides}
            elem.attrib.update(marks)
            try:
                return elements.convert_polygon(elem, ctx)
            finally:
                for name in marks:
                    del elem.attrib[name]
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


def _filled(elem: ET.Element, ctx: ConvertContext) -> bool:
    """Whether the element is painted inside: SVG fills an open outline too, and in black where
    nothing says otherwise."""
    fill = (utils._get_attr(elem, "fill", ctx) or "black").strip().lower()
    return fill not in ("none", "transparent")


def _as_elbow(
    elem: ET.Element,
    ctx: ConvertContext,
    points: list[tuple[float, float]],
    convert: Callable[[ET.Element, ConvertContext], ShapeResult | None],
) -> ShapeResult | None:
    elbow = None
    if (
        points
        and not _filled(elem, ctx)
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
    if len(corners) == 2:
        # One segment encloses nothing: without a fill it becomes PowerPoint's own line.
        elem = ET.Element(elem.tag, {**elem.attrib, "fill": "none"})
    return _as_elbow(elem, ctx, corners, elements.convert_polyline)


@dataclass(frozen=True)
class Sector:
    """A slice of a circle: PowerPoint's block arc (a ring's slice) or pie, drawn clockwise from
    `start` to `end` (degrees, 0 at three o'clock, y down) in the circle's box."""

    preset: str
    cx: float
    cy: float
    radius: float
    start: float
    end: float
    inner: float = 0.0

    def marks(self) -> dict[str, str]:
        guides = {"adj1": _angle(self.start), "adj2": _angle(self.end)}
        if self.preset == "blockArc":
            guides["adj3"] = round((self.radius - self.inner) / (2 * self.radius) * 100000)
        left, top, side = self.cx - self.radius, self.cy - self.radius, 2 * self.radius
        return {
            "data-pptx-prst": self.preset,
            "data-pptx-frame": f"{left:g} {top:g} {side:g} {side:g}",
            **{f"data-pptx-av-{k}": f"val {v}" for k, v in guides.items()},
        }


def _angle(degrees: float) -> int:
    return round(degrees % 360 * 60000) % 21600000


def _centre(
    a: tuple[float, float], b: tuple[float, float], radius: float, large: bool, sweep: bool
) -> tuple[float, float] | None:
    """The centre of the circle an SVG arc of this radius and flags draws from a to b."""
    hx, hy = (a[0] - b[0]) / 2, (a[1] - b[1]) / 2
    half = math.hypot(hx, hy)
    if half < _TOLERANCE or half > radius + _TOLERANCE:
        return None
    reach = math.sqrt(max(0.0, radius * radius - half * half)) / half
    sign = -1 if large == sweep else 1
    return (a[0] + b[0]) / 2 + sign * reach * hy, (a[1] + b[1]) / 2 - sign * reach * hx


def _arc(args: list[float]) -> tuple[float, bool, bool, tuple[float, float]] | None:
    rx, ry, _rotation, large, sweep, x, y = args
    if abs(rx - ry) > _TOLERANCE:
        return None  # an ellipse's slice: no preset draws it
    return rx, bool(large), bool(sweep), (x, y)


def _at(centre: tuple[float, float], point: tuple[float, float]) -> float:
    return math.degrees(math.atan2(point[1] - centre[1], point[0] - centre[0]))


def sector_of(d: str, filled: bool = True) -> Sector | None:
    """The preset a path's outline is: a ring's slice (outer arc, line in, inner arc back,
    close) is a block arc, a pie's (centre, line out, arc, close, from either end) a pie, one
    arc closed by its chord a chord, and one open arc a plain arc when nothing fills it."""
    try:
        commands = paths.svg_path_to_absolute(paths.parse_svg_path(d))
    except ValueError:
        return None
    steps = [c.cmd for c in commands]
    closed = bool(steps) and steps[-1] == "Z"
    if closed:
        steps, commands = steps[:-1], commands[:-1]
    if steps == ["M", "A"] and (closed or not filled):
        return _single_arc("chord" if closed else "arc", commands)
    if steps == ["M", "A", "L", "A"]:
        return _ring_slice(commands)
    if steps == ["M", "L", "A"]:
        centre = (commands[0].args[0], commands[0].args[1])
        return _pie_slice(centre, (commands[1].args[0], commands[1].args[1]), commands[2].args)
    if steps == ["M", "A", "L"]:
        arc = commands[1].args
        start = (commands[0].args[0], commands[0].args[1])
        return _pie_slice((commands[2].args[0], commands[2].args[1]), start, arc)
    return None


def _ring_slice(commands: list[Any]) -> Sector | None:
    p1 = (commands[0].args[0], commands[0].args[1])
    outer, inner = _arc(commands[1].args), _arc(commands[3].args)
    if outer is None or inner is None or outer[2] == inner[2]:
        return None
    radius, large, sweep, p2 = outer
    small, _, _, p4 = inner
    p3 = (commands[2].args[0], commands[2].args[1])
    centre = _centre(p1, p2, radius, large, sweep)
    if centre is None or not 0 < small < radius:
        return None
    for point, size in ((p3, small), (p4, small)):
        if abs(math.dist(point, centre) - size) > _TOLERANCE:
            return None
    # The inner arc comes back along the same angles: p3 beneath p2, p4 beneath p1.
    if math.dist(p3, _toward(centre, p2, small)) > _TOLERANCE * 1.5:
        return None
    if math.dist(p4, _toward(centre, p1, small)) > _TOLERANCE * 1.5:
        return None
    first, last = (p1, p2) if sweep else (p2, p1)
    return Sector("blockArc", *centre, radius, _at(centre, first), _at(centre, last), small)


def _single_arc(preset: str, commands: list[Any]) -> Sector | None:
    parsed = _arc(commands[1].args)
    if parsed is None:
        return None
    radius, large, sweep, end = parsed
    start = (commands[0].args[0], commands[0].args[1])
    centre = _centre(start, end, radius, large, sweep)
    if centre is None:
        return None
    first, last = (start, end) if sweep else (end, start)
    return Sector(preset, *centre, radius, _at(centre, first), _at(centre, last))


def _pie_slice(
    centre: tuple[float, float], rim: tuple[float, float], arc: list[float]
) -> Sector | None:
    parsed = _arc(arc)
    if parsed is None:
        return None
    radius, large, sweep, other = parsed
    found = _centre(rim, other, radius, large, sweep)
    if found is None or math.dist(found, centre) > _TOLERANCE * 1.5:
        return None
    first, last = (rim, other) if sweep else (other, rim)
    return Sector("pie", *centre, radius, _at(centre, first), _at(centre, last))


def _toward(
    centre: tuple[float, float], point: tuple[float, float], size: float
) -> tuple[float, float]:
    length = math.dist(centre, point)
    return (
        centre[0] + (point[0] - centre[0]) * size / length,
        centre[1] + (point[1] - centre[1]) * size / length,
    )


def convert_path(elem: ET.Element, ctx: ConvertContext) -> ShapeResult | None:
    if elem.get("data-pptx-prst") is None and not elem.get("transform"):
        sector = sector_of(elem.get("d", ""), filled=_filled(elem, ctx))
        if sector is not None:
            marks = sector.marks()
            elem.attrib.update(marks)
            try:
                return elements.convert_path(elem, ctx)
            finally:
                for name in marks:
                    del elem.attrib[name]
    return _as_elbow(elem, ctx, _path_points(elem.get("d", "")), elements.convert_path)
