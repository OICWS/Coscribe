"""How wide a drawn line in a picture really is.

picture_measure counted the ink pixels across a stroke. That reads a line a pixel or two too
wide: the soft edge a renderer draws is partly counted as ink, and across a slanted curve a
column of pixels is longer than the line is wide. OfficeVal 053's redrawn cables and legend
lines came out at 3.4 pt where the original was about 2 pt, outside the width the task checks.
Here each pixel counts as the share of ink it holds, and the sum is turned to the slant.
"""

from __future__ import annotations

import math
from typing import Any, Protocol

Run = tuple[int, int, int]  # (y, first x, last x)
Colour = tuple[int, int, int]

# Steps at each end that hold an arrowhead or the curl of a curve's end are left out.
_ENDS = 0.2
# The slant is read over this many steps either side.
_REACH = 3
# Ink this close to the colour beside it can't be weighed.
_FAINT = 30
_CLEAR = 0.4


class Mark(Protocol):
    left: int
    top: int
    right: int
    bottom: int
    runs: list[Run]


def stroke_width(mark: Mark, pixels: Any, size: tuple[int, int], ink: Colour) -> float | None:
    """The width of a long thin mark in pixels, to a tenth; None when it can't be weighed."""
    along_x = mark.right - mark.left >= mark.bottom - mark.top
    inked: dict[int, set[int]] = {}  # the ink pixels across the stroke at each step
    for y, first, last in mark.runs:
        for x in range(first, last + 1):
            inked.setdefault(x if along_x else y, set()).add(y if along_x else x)
    steps = sorted(inked)
    cut = int(len(steps) * _ENDS)
    centre = {k: (min(inked[k]) + max(inked[k])) / 2 for k in steps}
    limit = size[1] if along_x else size[0]

    def pixel(step: int, across: int) -> Colour:
        value = pixels[step, across] if along_x else pixels[across, step]
        return int(value[0]), int(value[1]), int(value[2])

    widths = []
    for k in steps[cut : len(steps) - cut]:
        low, high = min(inked[k]) - 2, max(inked[k]) + 2
        if low < 0 or high >= limit:
            continue
        before, after = pixel(k, low), pixel(k, high)
        ground = tuple((a + b) / 2 for a, b in zip(before, after, strict=True))
        channel = max(range(3), key=lambda c: abs(ink[c] - ground[c]))
        full = ink[channel] - ground[channel]
        # Ink on either side (a frame cut by the picture's edge, a crossing line) is no ground.
        sides = (before[channel], after[channel])
        if abs(full) < _FAINT or any(abs(v - ink[channel]) < _CLEAR * abs(full) for v in sides):
            continue
        share = sum(
            min(1.0, max(0.0, (pixel(k, a)[channel] - ground[channel]) / full))
            for a in range(low + 1, high)
            # a soft edge is next to ink; a fill between two edges of an outline is not
            if a in inked[k] or a - 1 in inked[k] or a + 1 in inked[k]
        )
        if k - _REACH in centre and k + _REACH in centre:
            slope = (centre[k + _REACH] - centre[k - _REACH]) / (2 * _REACH)
            share /= math.sqrt(1 + slope * slope)
        widths.append(share)
    if not widths:
        return None
    widths.sort()
    return round(widths[len(widths) // 2], 1)
