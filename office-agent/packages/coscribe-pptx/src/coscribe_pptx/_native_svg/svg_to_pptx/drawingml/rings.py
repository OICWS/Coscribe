"""Outlines of the ring segments a dashed ``<circle>`` draws."""

from __future__ import annotations

import math

from .context import AffineMatrix
from .utils import px_to_emu, transform_point


def _arc_end(
    linecap: str | None, r: float, half_sw: float, gap_len: float,
) -> list[tuple[float, float]]:
    """Return the outline of one stroke end, from the outer edge to the inner.

    Each point is a radius and a distance beyond the end. The two ends of an
    almost closed ring meet halfway: an outline that crosses itself would show
    a hole in renderers that fill by the even-odd rule.
    """
    reach = min(half_sw, gap_len / 2 * (r - half_sw) / r)
    if reach <= 0:
        return []
    if linecap == 'square':
        return [(r + half_sw, reach), (r - half_sw, reach)]
    if linecap == 'round':
        turns = [math.pi * i / 16 for i in range(1, 16)]
        return [(r + half_sw * math.cos(t), reach * math.sin(t)) for t in turns]
    return []


def build_arc_ring_path(
    cx: float, cy: float, r: float,
    stroke_width: float,
    start_len: float, end_len: float,
    matrix: AffineMatrix,
    linecap: str | None = None,
) -> tuple[str, int, int, int, int]:
    """Build a filled annular-sector (donut segment) as DrawingML custGeom.

    SVG donut charts use stroke-dasharray on a circle to draw arc segments.
    DrawingML cannot reproduce this, so we convert each arc segment into a
    filled ring shape (outer arc -> line -> inner arc -> close). ``start_len``
    and ``end_len`` are lengths along the circle, which SVG draws clockwise
    from three o'clock. ``matrix`` takes the circle's own pixels to the slide.

    Returns:
        (geom_xml, min_x_emu, min_y_emu, w_emu, h_emu).
    """
    circumference = 2 * math.pi * r
    if circumference <= 0:
        return '', 0, 0, 0, 0

    start_angle = start_len / r
    end_angle = end_len / r

    half_sw = stroke_width / 2
    r_outer = r + half_sw
    r_inner = r - half_sw

    num_segments = max(16, int(abs(end_angle - start_angle) / (math.pi / 32)))
    angles = [
        start_angle + (end_angle - start_angle) * i / num_segments
        for i in range(num_segments + 1)
    ]

    outer_pts = [(cx + r_outer * math.cos(a), cy + r_outer * math.sin(a)) for a in angles]
    inner_pts = [(cx + r_inner * math.cos(a), cy + r_inner * math.sin(a)) for a in reversed(angles)]

    cap = _arc_end(linecap, r, half_sw, circumference - (end_len - start_len))

    def beyond(angle: float, radius: float, along: float) -> tuple[float, float]:
        return (
            cx + radius * math.cos(angle) - along * math.sin(angle),
            cy + radius * math.sin(angle) + along * math.cos(angle),
        )

    end_pts = [beyond(end_angle, radius, along) for radius, along in cap]
    start_pts = [beyond(start_angle, radius, -along) for radius, along in reversed(cap)]

    all_pts = [
        transform_point(matrix, px, py)
        for px, py in outer_pts + end_pts + inner_pts + start_pts
    ]

    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    width = max_x - min_x
    height = max_y - min_y

    if width < 0.5 or height < 0.5:
        return '', 0, 0, 0, 0

    w_emu = px_to_emu(width)
    h_emu = px_to_emu(height)

    lines: list[str] = []
    for i, (px, py) in enumerate(all_pts):
        lx = px_to_emu(px - min_x)
        ly = px_to_emu(py - min_y)
        if i == 0:
            lines.append(f'<a:moveTo><a:pt x="{lx}" y="{ly}"/></a:moveTo>')
        else:
            lines.append(f'<a:lnTo><a:pt x="{lx}" y="{ly}"/></a:lnTo>')
    lines.append('<a:close/>')

    path_xml = '\n'.join(lines)
    geom = f'''<a:custGeom>
<a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>
<a:rect l="l" t="t" r="r" b="b"/>
<a:pathLst><a:path w="{w_emu}" h="{h_emu}">
{path_xml}
</a:path></a:pathLst>
</a:custGeom>'''

    return geom, px_to_emu(min_x), px_to_emu(min_y), w_emu, h_emu


def drawn_dash(
    dash: float, gap: float, offset: float, circumference: float,
) -> tuple[float, float] | None:
    """Return the ends of the one dash a circle shows, as lengths along it.

    The pattern repeats every ``dash + gap``, at least once around. A dash cut
    by the start of the circle continues at its end, so the two pieces are one
    arc whose start is negative.
    """
    period = max(dash + gap, circumference)
    first = -offset % period - period
    pieces = [
        (max(0.0, start), min(circumference, start + dash))
        for start in (first, first + period)
    ]
    drawn = [(start, end) for start, end in pieces if end > start]
    if len(drawn) == 2:
        return drawn[1][0] - circumference, drawn[0][1]
    return drawn[0] if drawn else None


def ring_gradient_axis(
    axis: tuple[float, float, float, float],
    circle: tuple[float, float, float],
    matrix: AffineMatrix,
    corner: tuple[float, float],
) -> tuple[float, float, float, float]:
    """Return a gradient's axis on the slide, in pixels from a segment's corner.

    The gradient belongs to the whole circle, given by its centre and radius.
    An uneven scale slants the bands of one colour against the axis, and
    PowerPoint's bands always cross it at a right angle, so the axis returned
    is square to the slanted bands.
    """
    x1, y1, x2, y2 = axis
    cx, cy, r = circle
    start, end, beside = (
        transform_point(matrix, cx - r + x * 2 * r, cy - r + y * 2 * r)
        for x, y in ((x1, y1), (x2, y2), (x1 - (y2 - y1), y1 + (x2 - x1)))
    )
    across_x, across_y = start[1] - beside[1], beside[0] - start[0]
    reach = (
        (end[0] - start[0]) * across_x + (end[1] - start[1]) * across_y
    ) / (across_x ** 2 + across_y ** 2)
    left, top = start[0] - corner[0], start[1] - corner[1]
    return left, top, left + across_x * reach, top + across_y * reach
