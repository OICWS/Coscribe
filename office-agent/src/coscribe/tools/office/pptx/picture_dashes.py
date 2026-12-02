"""Dashed outlines in a picture that is to be redrawn as an editable slide.

Each dash of a dashed frame is an ink mark of its own, so picture_measure saw the sides of a
diagram's dashed group frames as lines of tiny text and the frames (and the faint tint inside
them) not at all. Rows and columns of short dashes that close a box are found here instead.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

Run = tuple[int, int, int]  # (y, first x, last x)
Colour = tuple[int, int, int]

# A dash of a dashed outline: at most this thick and this long, and this many in a row; pieces
# of one side further apart than _DASH_BREAK are two sides.
_DASH_THICK = 5
_DASH_LONG = 18
_DASH_COUNT = 5
_END_COUNT = 2
_DASH_BREAK = 100
# Colours further apart than this (largest channel difference) are different colours.
_DIFFERENT = 40


class Mark(Protocol):
    left: int
    top: int
    right: int
    bottom: int
    runs: list[Run]


M = TypeVar("M", bound=Mark)


@dataclass(frozen=True)
class Span:
    left: int
    top: int
    right: int
    bottom: int


def _apart(a: Colour, b: Colour) -> int:
    return max(abs(x - y) for x, y in zip(a, b, strict=True))


def _ink_colour(chain: Sequence[Mark], pixels: Any) -> Colour:
    sample = sorted((pixels[(r[1] + r[2]) // 2, r[0]] for m in chain for r in m.runs), key=sum)
    red, green, blue = sample[len(sample) // 3][:3]
    return int(red), int(green), int(blue)


def _dashes(marks: Sequence[M], across: bool, pixels: Any, count: int) -> list[list[M]]:
    """Runs of short dashes in a row (across) or a column, each a side of a dashed outline."""

    def along(m: Mark) -> tuple[int, int]:
        return (m.left, m.right) if across else (m.top, m.bottom)

    def thick(m: Mark) -> tuple[int, int]:
        return (m.top, m.bottom) if across else (m.left, m.right)

    short = [
        m
        for m in marks
        if thick(m)[1] - thick(m)[0] <= _DASH_THICK
        and 3 <= along(m)[1] - along(m)[0] <= _DASH_LONG
        and along(m)[1] - along(m)[0] >= thick(m)[1] - thick(m)[0]
    ]
    chains: list[list[M]] = []
    for mark in sorted(short, key=lambda m: along(m)[0]):
        centre = sum(thick(mark)) / 2
        for chain in chains:
            last = chain[-1]
            if (
                abs(sum(thick(last)) / 2 - centre) <= 1.5
                and 0 <= along(mark)[0] - along(last)[1] <= _DASH_LONG
            ):
                chain.append(mark)
                break
        else:
            chains.append([mark])
    chains = [c for c in chains if len(c) >= count]
    # A side crossed by an arrow or a label breaks into pieces on one line: join them back.
    joined: list[list[M]] = []
    for chain in sorted(chains, key=lambda c: along(c[0])[0]):
        centre = sum(thick(chain[0])) / 2
        for side in joined:
            if (
                abs(sum(thick(side[0])) / 2 - centre) <= 1.5
                and 0 <= along(chain[0])[0] - along(side[-1])[1] <= _DASH_BREAK
                and _apart(_ink_colour(side, pixels), _ink_colour(chain, pixels)) <= 2 * _DIFFERENT
            ):
                side.extend(chain)
                break
        else:
            joined.append(list(chain))
    return joined


def dashed_boxes(
    marks: list[M], pixels: Any, background: Colour
) -> tuple[list[tuple[Span, Colour | None, Colour, int]], list[M]]:
    """Outlines drawn in dashes: a row of dashes above one below it of the same reach, with a
    column of dashes down at least one end. Each dash is a mark of its own, so without this
    a dashed side is listed as a line of tiny text and the box (and its pale fill) not at all."""
    # A short box's ends hold only two or three dashes between its rounded corners; they are
    # taken only beside a pair of long rows.
    rows = _dashes(marks, True, pixels, _DASH_COUNT)
    columns = _dashes(marks, False, pixels, _END_COUNT)

    def span(chain: Sequence[Mark]) -> Span:
        return Span(
            min(m.left for m in chain),
            min(m.top for m in chain),
            max(m.right for m in chain),
            max(m.bottom for m in chain),
        )

    rows_at, columns_at = [span(c) for c in rows], [span(c) for c in columns]
    row_colours = [_ink_colour(c, pixels) for c in rows]
    column_colours = [_ink_colour(c, pixels) for c in columns]
    found: list[tuple[Span, Colour | None, Colour, int]] = []
    used_rows: set[int] = set()
    used_columns: set[int] = set()
    for i in sorted(range(len(rows)), key=lambda n: rows_at[n].top):
        top = rows_at[i]
        below = [
            j
            for j, bottom in enumerate(rows_at)
            if j != i
            and j not in used_rows
            and bottom.top - top.bottom >= 20
            and abs(top.left - bottom.left) <= 12
            and abs(top.right - bottom.right) <= 12
            and _apart(row_colours[i], row_colours[j]) <= 2 * _DIFFERENT
        ]
        if i in used_rows or not below:
            continue
        j = min(below, key=lambda n: rows_at[n].top)
        bottom = rows_at[j]
        left, right = min(top.left, bottom.left), max(top.right, bottom.right)
        sides = [
            k
            for k, c in enumerate(columns_at)
            if min(c.bottom, bottom.top) - max(c.top, top.bottom) >= 0.3 * (bottom.top - top.bottom)
            and (abs(c.left - left) <= _DASH_LONG or abs(c.right - right) <= _DASH_LONG)
            and _apart(column_colours[k], row_colours[i]) <= 2 * _DIFFERENT
        ]
        if not sides:
            continue
        box = Span(
            min([left] + [columns_at[k].left for k in sides]),
            top.top,
            max([right] + [columns_at[k].right for k in sides]),
            bottom.bottom,
        )
        thickness = max(1, round((top.bottom - top.top + bottom.bottom - bottom.top) / 2) - 1)
        found.append((box, _tint(pixels, box, background), row_colours[i], thickness))
        used_rows.update((i, j))
        used_columns.update(sides)
    dashes = {id(m) for n in used_rows for m in rows[n]}
    dashes |= {id(m) for n in used_columns for m in columns[n]}
    return found, [m for m in marks if id(m) not in dashes]


def _tint(pixels: Any, box: Span, background: Colour) -> Colour | None:
    """The fill just inside a dashed box's sides, or None where it is the background's."""
    inset = 8
    sample = []
    for y in (box.top + inset, box.bottom - inset):
        sample += [pixels[x, y] for x in range(box.left + inset, box.right - inset, 3)]
    for x in (box.left + inset, box.right - inset):
        sample += [pixels[x, y] for y in range(box.top + inset, box.bottom - inset, 3)]
    if not sample:
        return None
    middle = [sorted(channel)[len(channel) // 2] for channel in zip(*sample, strict=True)]
    fill = (middle[0], middle[1], middle[2])
    return fill if _apart(fill, background) >= 2 else None
