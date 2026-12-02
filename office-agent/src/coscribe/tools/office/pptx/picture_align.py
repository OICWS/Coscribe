"""Which lines of text in a picture sit centred in the box around them.

measure_picture gave each line of text its left edge and width. The model placed text at the
left edge it was given, left-aligned, so lines the picture centres in a box came out ragged and
the box's text failed a check for centred text (OfficeVal 055's step descriptions). The listing
now says so where a line's middle is the middle of the box it is in.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

# A line this close to its box's middle (pixels, or this share of the box's width) is centred;
# a line nearly as wide as the box says nothing either way.
_NEAR = 3
_NEAR_SHARE = 0.03
_FULL = 0.9


class Span(Protocol):
    left: int
    top: int
    right: int
    bottom: int


def centred_note(line: Span, boxes: Iterable[Span]) -> str:
    """' centred in its box' where the smallest box around the line has it in the middle."""
    middle = (line.left + line.right) / 2, (line.top + line.bottom) / 2
    around = [
        b
        for b in boxes
        if b.left <= line.left and line.right <= b.right and b.top <= middle[1] <= b.bottom
    ]
    if not around:
        return ""
    box = min(around, key=lambda b: (b.right - b.left) * (b.bottom - b.top))
    width = box.right - box.left
    if line.right - line.left >= _FULL * width:
        return ""
    off = abs(middle[0] - (box.left + box.right) / 2)
    return " centred in its box" if off <= max(_NEAR, _NEAR_SHARE * width) else ""
