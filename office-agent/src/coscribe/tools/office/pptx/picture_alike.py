"""One style for the boxes and circles a picture repeats.

A diagram repeats a step's box or circle in one style, but each copy measures a little
differently: its soft edge, the text inside and compression shift the colour read for its border
by a few steps, and a 2 px border can read as 1 px. The model copied each reading, so one of five
identical boxes came out in another colour or a thinner border (OfficeVal 055's step boxes), and
one of five circles a little wider than the rest, too wide to pass as a circle.
Shapes of one size and fill are given the size and style most of them share.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any, TypeVar, cast

Colour = tuple[int, int, int]

# Shapes this close in width and height (share of the larger) and in fill (largest channel
# difference) are copies of one shape; it takes this many to call it a style.
_SIZE = 0.12
_FILL = 40
_COPIES = 3
# A copy this close to the common size (share of it) differs only by how its edge was read.
_RESIZE = 0.04


S = TypeVar("S", bound=tuple[Any, ...])


def _median(values: Sequence[int]) -> int:
    return sorted(values)[len(values) // 2]


def _colour(colours: Sequence[Colour]) -> Colour:
    return (
        _median([c[0] for c in colours]),
        _median([c[1] for c in colours]),
        _median([c[2] for c in colours]),
    )


def _copies(a: tuple[Any, ...], b: tuple[Any, ...]) -> bool:
    area_a, area_b = a[1], b[1]
    if abs(area_a.width - area_b.width) > _SIZE * max(area_a.width, area_b.width):
        return False
    if abs(area_a.height - area_b.height) > _SIZE * max(area_a.height, area_b.height):
        return False
    if (a[2] is None) != (b[2] is None) or (a[3] is None) != (b[3] is None):
        return False
    return a[2] is None or max(abs(x - y) for x, y in zip(a[2], b[2], strict=True)) <= _FILL


def alike(shapes: list[S]) -> list[S]:
    """Shapes as (share, area, fill, border, ...) with each set of copies in its common style:
    the median fill, border colour and border width (and corner, where there is one), and the
    median size, about each one's own centre, for a copy within a few percent of it. The area
    is a dataclass with left, top, right and bottom."""
    groups: list[list[int]] = []
    for i, shape in enumerate(shapes):
        for group in groups:
            if _copies(shapes[group[0]], shape):
                group.append(i)
                break
        else:
            groups.append([i])
    out = list(shapes)
    for group in groups:
        if len(group) < _COPIES:
            continue
        copies = [shapes[i] for i in group]
        fill = _colour([c[2] for c in copies]) if copies[0][2] is not None else None
        border = None
        if copies[0][3] is not None:
            border = (_colour([c[3][0] for c in copies]), _median([c[3][1] for c in copies]))
        width = _median([c[1].right - c[1].left for c in copies])
        height = _median([c[1].bottom - c[1].top for c in copies])
        for i in group:
            area = shapes[i][1]
            near_w = abs(area.right - area.left - width) <= _RESIZE * width
            if near_w and abs(area.bottom - area.top - height) <= _RESIZE * height:
                left = (area.left + area.right - width) // 2
                top = (area.top + area.bottom - height) // 2
                area = replace(area, left=left, top=top, right=left + width, bottom=top + height)
            rest = shapes[i][4:]
            if rest:
                rest = (sorted(c[4] for c in copies)[len(copies) // 2], *rest[1:])
            out[i] = cast(S, (shapes[i][0], area, fill, border, *rest))
    return out
