"""Measure a picture that is to be redrawn as an editable slide.

Asked to rebuild a flowchart or a diagram from a picture, the model judged sizes, colours and
font sizes by eye and was off by enough that checks on position, size and colour failed while
the page looked right (OfficeVal dev tasks 051 to 057). Published picture-to-slide work
(SlideCoder, EMNLP 2025) and screenshot-to-code work (DCGen, FSE 2025) both cut the picture into
measured regions before writing any code. This does that with Pillow alone, in page coordinates,
so the numbers go straight into the page source.

Two passes. Regions: pixels that differ little from their neighbours, joined into areas; an
area whose outline (holes for its text and icons filled) is nearly its bounding box is a box,
round enough an ellipse, thin a line, and the colour just outside its edge is its border. Ink:
pixels far from the colour around them (a coarse median of the picture), joined into marks and
grouped into lines of text by height and spacing.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter

# A picture is measured at no more than this on its long side: enough for a 2 px border.
_WORK_SIDE = 1600
# Inside one region, neighbours differ by at most this per channel (after a 3 px median,
# which takes out the noise of a compressed picture).
_STEP = 16
# Ink differs from the colour around it by more than this.
_INK = 70
# Colours further apart than this (largest channel difference) are different colours.
_DIFFERENT = 40
# A pale tint this far from the background (largest channel) is a shape even when its edge
# fades in; one covering this share of the picture is shading of the background itself.
_FAINT = 10
_FAINT_LARGEST = 0.25
_LISTED = 90
# A dash of a dashed outline: at most this thick and this long, and this many in a row.
_DASH_THICK = 5
_DASH_LONG = 18
_DASH_COUNT = 5
_DASH_BREAK = 100
# A single mark this many times as tall as the usual line of text, and about as wide as
# tall, is an icon.
_ICON_HEIGHT = 1.8
_RUNS = re.compile(rb"\xff+")

Run = tuple[int, int, int]  # (y, first x, last x)


@dataclass
class _Area:
    left: int
    top: int
    right: int
    bottom: int
    filled: int  # pixels, holes in each row filled
    runs: list[Run]
    pixels: int = 0  # pixels, holes left out

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


@dataclass
class _Placement:
    """Where the picture lands on the page: proportions kept, centred."""

    scale: float
    x: float
    y: float

    def point(self, x: float, y: float) -> tuple[int, int]:
        return round(self.x + x * self.scale), round(self.y + y * self.scale)

    def length(self, value: float) -> float:
        return value * self.scale


def measure_picture(path: Path, page_width: float = 1280, page_height: float = 720) -> str:
    """The picture's boxes, ellipses, lines and text lines, in the page's coordinates."""
    with Image.open(path) as opened:
        picture = _flatten(opened)
    width, height = picture.size
    shrink = min(1.0, _WORK_SIDE / max(width, height))
    if shrink < 1.0:
        picture = picture.resize(
            (round(width * shrink), round(height * shrink)), Image.Resampling.LANCZOS
        )
    scale = min(page_width / width, page_height / height) / shrink
    work_w, work_h = picture.size
    place = _Placement(scale, (page_width - work_w * scale) / 2, (page_height - work_h * scale) / 2)
    pixels = picture.load()

    smooth = picture.filter(ImageFilter.MedianFilter(3))
    even = _even(smooth)
    areas = sorted(_areas(even), key=lambda a: -a.filled)
    # The background is the area with the most pixels of its own: a frame drawn round the page
    # encloses everything, so the area enclosing the most is not it.
    ground = max(areas, key=lambda a: a.pixels, default=None)
    background = _colour(pixels, ground.runs) if ground else (255, 255, 255)
    others = [a for a in areas if a is not ground]
    if ground is not None:
        others += _faint(smooth, even, ground, background)
    boxes, ellipses, diamonds, lines = _shapes(others, pixels, background, picture.size, ground)
    shapes = [a for _, a, *_ in boxes + ellipses + diamonds]
    texts, strokes, found = _text_lines(picture, pixels, shapes, background)
    # A dashed box's pale fill can be found as a box of its own: it is the same box.
    dashed = []
    for box, fill, colour, thickness in found:
        same = [b for b in boxes if _same_box(box, b[1])]
        corner = max((b[4] for b in same), default=0.0)
        boxes = [b for b in boxes if not any(b is c for c in same)]
        dashed.append((box, fill, colour, thickness, corner))
    strokes = [s for s in strokes if not any(_outlines(s[0], a) for a in shapes)]
    icons, texts = _icons(texts, shapes)

    x, y = place.point(0, 0)
    out = [
        f"Picture {width}x{height} px, drawn at x={x} y={y} "
        f"size {place.length(work_w):.0f}x{place.length(work_h):.0f} on a "
        f"{page_width:g}x{page_height:g} page (proportions kept, centred). "
        "All numbers below are page coordinates.",
        f"Background {_hex(background)}",
    ]
    out += _listing(
        "Boxes (x y width height fill border; a border straddles the edge, as an SVG stroke does; "
        "fill none is an outline over the background)",
        (_box_line(place, *b) for b in boxes),
    )
    out += _listing(
        "Ellipses (centre, radii, fill, border)", (_ellipse_line(place, *e) for e in ellipses)
    )
    out += _listing(
        "Diamonds (centre, width, height, fill, border)",
        (_diamond_line(place, *d) for d in diamonds),
    )
    out += _listing(
        "Dashed boxes (x y width height fill border; the border is dashed)",
        (_dashed_line(place, *d) for d in dashed),
    )
    out += _listing("Lines (from, to, colour, width)", (_line_line(place, *line) for line in lines))
    out += _listing(
        "Thin strokes: arrows, connectors and outlines (x y width height colour width; "
        "'arrow at' names the end that widens)",
        (_stroke_line(place, *t) for t in strokes),
    )
    out += _listing(
        "Icons: single drawn marks much taller than the text (x y width height main colour). "
        "Draw each as an icon or a few shapes filling this box, not as text and not smaller",
        (_icon_line(place, mark, colour) for mark, colour, _parts in icons),
    )
    out += _listing(
        "Text lines and small marks (x y width height colour, then the font size that height "
        "gives; a line of only small letters reads small)",
        (_text_line(place, *t) for t in texts),
    )
    return "\n".join(out)


def _flatten(picture: Image.Image) -> Image.Image:
    """Transparency onto white, as a page shows it."""
    if picture.mode in ("RGBA", "LA", "P"):
        rgba = picture.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(white, rgba).convert("RGB")
    return picture.convert("RGB")


def _largest_difference(a: Image.Image, b: Image.Image) -> Image.Image:
    red, green, blue = ImageChops.difference(a, b).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _even(picture: Image.Image) -> Image.Image:
    """255 where a pixel is close to all four neighbours."""
    right = _largest_difference(picture, ImageChops.offset(picture, -1, 0))
    down = _largest_difference(picture, ImageChops.offset(picture, 0, -1))
    step = ImageChops.lighter(right, down)
    step = ImageChops.lighter(step, ImageChops.offset(right, 1, 0))
    step = ImageChops.lighter(step, ImageChops.offset(down, 0, 1))
    return step.point(lambda v: 255 if v <= _STEP else 0)


def _faint(
    smooth: Image.Image, even: Image.Image, ground: _Area, background: Colour
) -> list[_Area]:
    """Pale shapes the background area swallowed: a light tint whose anti-aliased edge steps
    to the background in steps too small to part them. Split off by their distance from the
    background colour instead of from their neighbours."""
    inside = Image.new("L", smooth.size, 0)
    draw = ImageDraw.Draw(inside)
    for y, first, last in ground.runs:
        draw.line((first, y, last, y), fill=255)
    apart = _largest_difference(smooth, Image.new("RGB", smooth.size, background))
    tinted = apart.point(lambda v: 255 if v > _FAINT else 0)
    mask = ImageChops.multiply(ImageChops.multiply(even, tinted), inside)
    size = smooth.size[0] * smooth.size[1]
    return [a for a in _areas(mask) if a.filled < _FAINT_LARGEST * size]


def _components(mask: Image.Image) -> list[list[Run]]:
    """Runs of white pixels joined into 4-connected components, row by row (union-find)."""
    width, height = mask.size
    raw = mask.tobytes()
    parent: list[int] = []
    runs: list[Run] = []

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    above: list[int] = []
    for y in range(height):
        row: list[int] = []
        start = 0
        offset = y * width
        for match in _RUNS.finditer(raw, offset, offset + width):
            first, last = match.start() - offset, match.end() - 1 - offset
            index = len(runs)
            runs.append((y, first, last))
            parent.append(index)
            row.append(index)
            while start < len(above) and runs[above[start]][2] < first:
                start += 1
            k = start
            while k < len(above) and runs[above[k]][1] <= last:
                a, b = root(index), root(above[k])
                if a != b:
                    parent[a] = b
                k += 1
        above = row
    groups: dict[int, list[Run]] = {}
    for i, run in enumerate(runs):
        groups.setdefault(root(i), []).append(run)
    return list(groups.values())


def _areas(mask: Image.Image) -> list[_Area]:
    areas = []
    for runs in _components(mask):
        spans: dict[int, list[int]] = {}
        for y, first, last in runs:
            span = spans.setdefault(y, [first, last])
            span[0] = min(span[0], first)
            span[1] = max(span[1], last)
        filled = sum(last - first + 1 for first, last in spans.values())
        if filled < 12:
            continue
        areas.append(
            _Area(
                min(first for first, _ in spans.values()),
                min(spans),
                max(last for _, last in spans.values()) + 1,
                max(spans) + 1,
                filled,
                runs,
                sum(last - first + 1 for _, first, last in runs),
            )
        )
    return areas


Colour = tuple[int, int, int]
Border = tuple[Colour, int]  # colour, thickness in pixels
# share, area, fill (None: an outline only), border, corner
Box = tuple[float, "_Area", Colour | None, Border | None, float]
Round = tuple[float, "_Area", Colour, Border | None]  # an ellipse or a diamond
Line = tuple["_Area", Colour, int]


def _colour(pixels: Any, runs: list[Run]) -> Colour:
    sample = [pixels[(first + last) // 2, y] for y, first, last in runs[:: max(1, len(runs) // 40)]]
    red, green, blue = (sorted(c[i] for c in sample)[len(sample) // 2] for i in range(3))
    return red, green, blue


def _apart(a: Colour, b: Colour) -> int:
    return max(abs(a[i] - b[i]) for i in range(3))


def _border(
    pixels: Any, area: _Area, fill: Colour, background: Colour, size: tuple[int, int]
) -> tuple[Colour, int] | None:
    """The colour just outside the area's four sides and how many pixels it is thick."""
    width, height = size
    middle_x, middle_y = (area.left + area.right) // 2, (area.top + area.bottom) // 2
    rays = (
        ((middle_x, area.top - 1), (0, -1)),
        ((middle_x, area.bottom), (0, 1)),
        ((area.left - 1, middle_y), (-1, 0)),
        ((area.right, middle_y), (1, 0)),
    )
    found: list[tuple[Colour, int]] = []
    for (x, y), (dx, dy) in rays:
        stroke: list[Colour] = []
        for _ in range(14):
            if not (0 <= x < width and 0 <= y < height):
                break
            pixel = pixels[x, y]
            if _apart(pixel, fill) > _DIFFERENT and _apart(pixel, background) > _DIFFERENT:
                stroke.append(pixel)
            elif stroke:
                break
            x, y = x + dx, y + dy
        if stroke:
            strongest = max(stroke, key=lambda c: _apart(c, background))
            # Anti-aliased pixels on either side count for half each.
            core = sum(
                1 for c in stroke if _apart(c, background) >= 0.6 * _apart(strongest, background)
            )
            found.append((strongest, max(1, core + (len(stroke) - core) // 2)))
    if len(found) < 3:
        return None
    red, green, blue = (sorted(c[i] for c, _ in found)[len(found) // 2] for i in range(3))
    thickness = sorted(n for _, n in found)[len(found) // 2]
    return (red, green, blue), thickness


def _shapes(
    areas: list[_Area],
    pixels: Any,
    background: Colour,
    size: tuple[int, int],
    ground: _Area | None = None,
) -> tuple[list[Box], list[Round], list[Round], list[Line]]:
    boxes: list[Box] = []
    ellipses: list[Round] = []
    diamonds: list[Round] = []
    lines: list[Line] = []
    for area in areas:
        thin = min(area.width, area.height)
        long = max(area.width, area.height)
        fill_share = area.filled / (area.width * area.height)
        fill = _colour(pixels, area.runs)
        if thin <= 6 and long >= 36 and long >= 4 * thin:  # shorter is a letter's stroke
            lines.append((area, fill, thin))
            continue
        if area.width < 14 or area.height < 12:
            continue
        if area.pixels < 0.35 * area.filled:
            if (
                fill_share >= 0.86
                and ground is not None
                and _encloses(area, ground)
                and _apart(fill, background) > _DIFFERENT
            ):
                boxes.append((fill_share, *_frame(area, fill, pixels, background)))
            continue  # a ring: the border of the region inside it, which reports it
        border = _border(pixels, area, fill, background, size)
        round_enough = 0.70 <= fill_share < 0.86 and 0.8 < area.width / area.height < 1.25
        if fill_share >= 0.86 and not round_enough:
            missing = max(0.0, area.width * area.height - area.filled) / 4
            corner = math.sqrt(missing / (1 - math.pi / 4))
            boxes.append((fill_share, area, fill, border, corner))
        elif 0.70 <= fill_share < 0.86:
            ellipses.append((fill_share, area, fill, border))
        elif 0.42 <= fill_share < 0.62 and _pointed(area):
            diamonds.append((fill_share, area, fill, border))
    boxes.sort(key=lambda b: (b[1].top // 8, b[1].left))
    ellipses.sort(key=lambda e: (e[1].top // 8, e[1].left))
    diamonds.sort(key=lambda d: (d[1].top // 8, d[1].left))
    lines.sort(key=lambda line: (line[0].top // 8, line[0].left))
    return boxes, ellipses, diamonds, lines


def _encloses(outer: _Area, inner: _Area) -> bool:
    return (
        outer.left <= inner.left
        and outer.top <= inner.top
        and outer.right >= inner.right
        and outer.bottom >= inner.bottom
    )


def _frame(
    ring: _Area, colour: Colour, pixels: Any, background: Colour
) -> tuple[_Area, None, Border, float]:
    """A ring round the background: an unfilled box, its border centred on the ring."""
    # Counted on the picture across the top side: the smoothed area is thinner than the line.
    middle = (ring.left + ring.right) // 2
    column = [pixels[middle, y] for y in range(max(0, ring.top - 3), ring.top + 14)]
    strongest = max(_apart(c, background) for c in column)
    core = sum(1 for c in column if _apart(c, background) >= 0.6 * strongest)
    edge = sum(1 for c in column if _DIFFERENT < _apart(c, background) < 0.6 * strongest)
    thickness = max(1, core + edge // 2)
    half = thickness // 2
    inside = replace(
        ring,
        left=ring.left + half,
        top=ring.top + half,
        right=ring.right - half,
        bottom=ring.bottom - half,
    )
    return inside, None, (colour, thickness), 0.0


def _pointed(area: _Area) -> bool:
    """Widest across the middle row and narrow at a quarter and three quarters: a diamond."""
    spans: dict[int, list[int]] = {}
    for y, first, last in area.runs:
        span = spans.setdefault(y, [first, last])
        span[0] = min(span[0], first)
        span[1] = max(span[1], last)

    def across(share: float) -> int:
        y = area.top + round(share * (area.height - 1))
        span = spans.get(y)
        return span[1] - span[0] + 1 if span else 0

    middle = across(0.5)
    return middle >= 0.85 * area.width and abs(across(0.25) - middle / 2) <= 0.2 * middle


@dataclass
class _Mark:
    left: int
    top: int
    right: int
    bottom: int
    runs: list[Run]


def _text_lines(
    picture: Image.Image, pixels: Any, containers: list[_Area], background: Colour
) -> tuple[
    list[tuple[_Mark, Colour, int]],
    list[tuple[_Mark, Colour, float, str]],
    list[tuple[_Mark, Colour | None, Colour, int]],
]:
    width, height = picture.size
    # The colour around each pixel: a median taken on a quarter-size copy, so it stays fast.
    small = picture.resize((max(1, width // 4), max(1, height // 4)), Image.Resampling.BILINEAR)
    around = small.filter(ImageFilter.MedianFilter(5)).resize(
        (width, height), Image.Resampling.BILINEAR
    )
    ink = _largest_difference(picture, around).point(lambda v: 255 if v > _INK else 0)
    marks = []
    strokes = []
    for runs in _components(ink):
        mark = _Mark(
            min(r[1] for r in runs),
            min(r[0] for r in runs),
            max(r[2] for r in runs) + 1,
            max(r[0] for r in runs) + 1,
            runs,
        )
        size = sum(r[2] - r[1] + 1 for r in runs)
        if size < 5:
            continue
        stroke = _stroke(mark, size)
        if stroke is not None:
            sample = [pixels[(r[1] + r[2]) // 2, r[0]] for r in runs[:: max(1, len(runs) // 30)]]
            sample.sort(key=sum)
            strokes.append((mark, sample[len(sample) // 3], *stroke))
        elif mark.bottom - mark.top <= 80 and mark.right - mark.left <= 120:
            marks.append(mark)
    dashed, marks = _dashed_boxes(marks, pixels, background)

    def home(mark: _Mark) -> int:
        cx, cy = (mark.left + mark.right) / 2, (mark.top + mark.bottom) / 2
        inside = [
            i for i, c in enumerate(containers) if c.left <= cx < c.right and c.top <= cy < c.bottom
        ]
        return min(inside, key=lambda i: containers[i].filled) if inside else -1

    groups: list[list[_Mark]] = []
    homes: list[int] = []
    for mark in sorted(marks, key=lambda m: m.left):
        where = home(mark)
        mark_height = mark.bottom - mark.top
        for group, group_home in zip(groups, homes, strict=True):
            top = min(m.top for m in group)
            bottom = max(m.bottom for m in group)
            line_height = bottom - top
            overlap = min(bottom, mark.bottom) - max(top, mark.top)
            gap = mark.left - max(m.right for m in group)
            if (
                group_home == where
                and overlap >= 0.5 * min(line_height, mark_height)
                and gap <= max(4, 0.8 * max(line_height, mark_height))
                and max(line_height, mark_height) <= 1.8 * max(1, min(line_height, mark_height)) + 4
            ):
                group.append(mark)
                break
        else:
            groups.append([mark])
            homes.append(where)
    lines = []
    for group in groups:
        line = _Mark(
            min(m.left for m in group),
            min(m.top for m in group),
            max(m.right for m in group),
            max(m.bottom for m in group),
            [],
        )
        ink_pixels = sum(r[2] - r[1] + 1 for m in group for r in m.runs)
        if len(group) < 2 and ink_pixels < 40:
            continue
        sample = [pixels[(r[1] + r[2]) // 2, r[0]] for m in group for r in m.runs[::2]]
        sample.sort(key=sum)
        lines.append((line, sample[len(sample) // 3], len(group)))
    lines.sort(key=lambda t: (t[0].top // 6, t[0].left))
    strokes.sort(key=lambda t: (t[0].top // 6, t[0].left))
    return lines, strokes, dashed


def _ink_colour(chain: list[_Mark], pixels: Any) -> Colour:
    sample = sorted((pixels[(r[1] + r[2]) // 2, r[0]] for m in chain for r in m.runs), key=sum)
    red, green, blue = sample[len(sample) // 3][:3]
    return int(red), int(green), int(blue)


def _dashes(marks: list[_Mark], across: bool, pixels: Any) -> list[list[_Mark]]:
    """Runs of short dashes in a row (across) or a column, each a side of a dashed outline."""

    def along(m: _Mark) -> tuple[int, int]:
        return (m.left, m.right) if across else (m.top, m.bottom)

    def thick(m: _Mark) -> tuple[int, int]:
        return (m.top, m.bottom) if across else (m.left, m.right)

    short = [
        m
        for m in marks
        if thick(m)[1] - thick(m)[0] <= _DASH_THICK
        and 3 <= along(m)[1] - along(m)[0] <= _DASH_LONG
        and along(m)[1] - along(m)[0] >= thick(m)[1] - thick(m)[0]
    ]
    chains: list[list[_Mark]] = []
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
    chains = [c for c in chains if len(c) >= _DASH_COUNT]
    # A side crossed by an arrow or a label breaks into pieces on one line: join them back.
    joined: list[list[_Mark]] = []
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


def _dashed_boxes(
    marks: list[_Mark], pixels: Any, background: Colour
) -> tuple[list[tuple[_Mark, Colour | None, Colour, int]], list[_Mark]]:
    """Outlines drawn in dashes: a row of dashes above one below it of the same reach, with a
    column of dashes down at least one end. Each dash is a mark of its own, so without this
    a dashed side is listed as a line of tiny text and the box (and its pale fill) not at all."""
    rows, columns = _dashes(marks, True, pixels), _dashes(marks, False, pixels)

    def span(chain: list[_Mark]) -> _Mark:
        return _Mark(
            min(m.left for m in chain),
            min(m.top for m in chain),
            max(m.right for m in chain),
            max(m.bottom for m in chain),
            [],
        )

    rows_at, columns_at = [span(c) for c in rows], [span(c) for c in columns]
    row_colours = [_ink_colour(c, pixels) for c in rows]
    column_colours = [_ink_colour(c, pixels) for c in columns]
    found: list[tuple[_Mark, Colour | None, Colour, int]] = []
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
        box = _Mark(
            min([left] + [columns_at[k].left for k in sides]),
            top.top,
            max([right] + [columns_at[k].right for k in sides]),
            bottom.bottom,
            [],
        )
        thickness = max(1, round((top.bottom - top.top + bottom.bottom - bottom.top) / 2) - 1)
        found.append((box, _tint(pixels, box, background), row_colours[i], thickness))
        used_rows.update((i, j))
        used_columns.update(sides)
    dashes = {id(m) for n in used_rows for m in rows[n]}
    dashes |= {id(m) for n in used_columns for m in columns[n]}
    return found, [m for m in marks if id(m) not in dashes]


def _tint(pixels: Any, box: _Mark, background: Colour) -> Colour | None:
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


def _dashed_line(
    place: _Placement,
    box: _Mark,
    fill: Colour | None,
    colour: Colour,
    thickness: int,
    corner: float,
) -> str:
    x, y = place.point(box.left, box.top)
    width, height = place.length(box.right - box.left), place.length(box.bottom - box.top)
    text = (
        f"{x} {y} {width:.0f} {height:.0f} fill {_hex(fill) if fill else 'none'} "
        f"border {_hex(colour)} {place.length(thickness):.1f}"
    )
    if place.length(corner) >= 3:
        text += f" corner radius {place.length(corner):.0f}"
    return text


def _stroke(mark: _Mark, size: int) -> tuple[float, str] | None:
    """How wide a long thin mark is, and which end widens into an arrowhead."""
    width, height = mark.right - mark.left, mark.bottom - mark.top
    if max(width, height) < 30:
        return None
    across: dict[int, int] = {}  # pixels across the stroke at each step along it
    reach_of: dict[int, list[int]] = {}  # first and last pixel across it: an open arrowhead
    for y, first, last in mark.runs:
        if width >= height:
            for x in range(first, last + 1):
                across[x] = across.get(x, 0) + 1
                span = reach_of.setdefault(x, [y, y])
                span[0], span[1] = min(span[0], y), max(span[1], y)
        else:
            across[y] = across.get(y, 0) + last - first + 1
            span = reach_of.setdefault(y, [first, last])
            span[0], span[1] = min(span[0], first), max(span[1], last)
    counts = sorted(across.values())
    thickness = counts[len(counts) // 2]
    # An outline drawn thin (a dashed frame, an elbow) also passes: its length is the pixel count.
    if thickness > 6 or size > 8 * max(width, height) * max(1, thickness):
        return None
    straight = min(width, height) <= 3 * thickness + 12
    elbow = max(width, height) >= 80 and min(width, height) >= 30
    if not (straight or elbow):
        return None  # an icon drawn in outline, not a connector
    if elbow and size >= 1.6 * (width + height) * thickness:
        return float(thickness), "frame"  # all four sides: an outline, perhaps dashed
    steps = sorted(across)
    reach = max(3, len(steps) // 5)
    start = max(reach_of[k][1] - reach_of[k][0] + 1 for k in steps[:reach])
    end = max(reach_of[k][1] - reach_of[k][0] + 1 for k in steps[-reach:])
    widens = ""
    if max(start, end) < 2.5 * thickness and max(width, height) < 45:
        return None  # short and plain: a letter's stroke, not a connector
    if max(start, end) >= 2.5 * thickness and max(start, end) >= 6:
        if width >= height:
            widens = "arrow at right" if end > start else "arrow at left"
        else:
            widens = "arrow at bottom" if end > start else "arrow at top"
    return float(thickness), widens


def _hex(colour: Iterable[int]) -> str:
    return "#" + "".join(f"{v:02X}" for v in colour)


def _listing(title: str, rows: Iterable[str]) -> list[str]:
    rows = list(rows)
    if not rows:
        return []
    shown = rows[:_LISTED]
    more = [f"  ... {len(rows) - _LISTED} more"] if len(rows) > _LISTED else []
    return [f"{title}:"] + [f"  {row}" for row in shown] + more


def _box_line(
    place: _Placement,
    _share: float,
    area: _Area,
    fill: Colour | None,
    border: tuple[Colour, int] | None,
    corner: float,
) -> str:
    stroke = border[1] if border else 0
    x, y = place.point(area.left - stroke / 2, area.top - stroke / 2)
    width, height = place.length(area.width + stroke), place.length(area.height + stroke)
    text = f"{x} {y} {width:.0f} {height:.0f} fill {_hex(fill) if fill else 'none'}"
    if border:
        text += f" border {_hex(border[0])} {place.length(stroke):.1f}"
    if place.length(corner) >= 3:
        text += f" corner radius {place.length(corner):.0f}"
    return text


def _ellipse_line(
    place: _Placement, _share: float, area: _Area, fill: Colour, border: tuple[Colour, int] | None
) -> str:
    stroke = border[1] if border else 0
    cx, cy = place.point((area.left + area.right) / 2, (area.top + area.bottom) / 2)
    text = (
        f"centre {cx},{cy} radii {place.length(area.width + stroke) / 2:.0f},"
        f"{place.length(area.height + stroke) / 2:.0f} fill {_hex(fill)}"
    )
    if border:
        text += f" border {_hex(border[0])} {place.length(stroke):.1f}"
    return text


def _line_line(place: _Placement, area: _Area, colour: Colour, thickness: int) -> str:
    if area.width >= area.height:
        middle = (area.top + area.bottom) / 2
        start, end = place.point(area.left, middle), place.point(area.right, middle)
    else:
        middle = (area.left + area.right) / 2
        start, end = place.point(middle, area.top), place.point(middle, area.bottom)
    return (
        f"{start[0]},{start[1]} to {end[0]},{end[1]} {_hex(colour)} {place.length(thickness):.1f}"
    )


def _text_line(place: _Placement, mark: _Mark, colour: Colour, parts: int) -> str:
    x, y = place.point(mark.left, mark.top)
    ink = place.length(mark.bottom - mark.top)
    # Chinese ink fills about 0.85 of the em; a Latin line with capitals or tall letters too.
    return (
        f"{x} {y} {place.length(mark.right - mark.left):.0f} {ink:.0f} {_hex(colour)} "
        f"font-size about {ink / 0.85:.0f}{' (one mark)' if parts == 1 else ''}"
    )


def _icons(
    texts: list[tuple[_Mark, Colour, int]], shapes: list[_Area]
) -> tuple[list[tuple[_Mark, Colour, int]], list[tuple[_Mark, Colour, int]]]:
    """Split out the marks that are pictures, not letters: one connected mark at least
    `_ICON_HEIGHT` times as tall as the picture's usual line of text, and not the outline of a
    box or ellipse already listed. A model read them as large one-letter text and drew the icon
    at the text's size, a third of the picture's."""
    # A line of three marks or more is words; two can be a dot beside a rule.
    words = sorted(m.bottom - m.top for m, _c, parts in texts if parts >= 3)
    if not words:
        return [], texts
    usual = words[len(words) // 2]

    def big(mark: _Mark) -> bool:
        height, width = mark.bottom - mark.top, mark.right - mark.left
        # A bar, a rule or a tall thin letter is not an icon: an icon is about as wide as tall.
        return height >= _ICON_HEIGHT * usual and width >= max(0.5 * height, usual)

    found = [
        t[0]
        for t in texts
        if t[2] == 1 and big(t[0]) and not any(_same_box(t[0], a) for a in shapes)
    ]
    singles = [t[0] for t in texts if t[2] == 1]
    icons, rest = [], []
    for entry in texts:
        mark = entry[0]
        if any(mark is m for m in found) and not _in_column(mark, singles):
            icons.append(entry)
        else:
            rest.append(entry)
    return icons, rest


def _in_column(mark: _Mark, marks: list[_Mark]) -> bool:
    """Whether another mark of its size sits right above or below it: a title set one large
    character per line reads as a column of single marks, and is text."""
    height = mark.bottom - mark.top
    for other in marks:
        if other is mark or abs(other.left - mark.left) > 0.3 * height:
            continue
        gap = max(other.top - mark.bottom, mark.top - other.bottom)
        if gap <= height and abs((other.bottom - other.top) - height) <= 0.3 * height:
            return True
    return False


def _same_box(mark: _Mark, area: _Area) -> bool:
    edges = (
        (mark.left, area.left),
        (mark.top, area.top),
        (mark.right, area.right),
        (mark.bottom, area.bottom),
    )
    return all(abs(a - b) <= 4 for a, b in edges)


def _icon_line(place: _Placement, mark: _Mark, colour: Colour) -> str:
    x, y = place.point(mark.left, mark.top)
    width, height = place.length(mark.right - mark.left), place.length(mark.bottom - mark.top)
    return f"{x} {y} {width:.0f} {height:.0f} {_hex(colour)}"


def _diamond_line(
    place: _Placement, _share: float, area: _Area, fill: Colour, border: Border | None
) -> str:
    cx, cy = place.point((area.left + area.right) / 2, (area.top + area.bottom) / 2)
    stroke = border[1] if border else 0
    text = (
        f"centre {cx},{cy} size {place.length(area.width + 1.4 * stroke):.0f}x"
        f"{place.length(area.height + 1.4 * stroke):.0f} fill {_hex(fill)}"
    )
    if border:
        text += f" border {_hex(border[0])} {place.length(stroke):.1f}"
    return text


def _stroke_line(
    place: _Placement, mark: _Mark, colour: Colour, thickness: float, widens: str
) -> str:
    x, y = place.point(mark.left, mark.top)
    text = (
        f"{x} {y} {place.length(mark.right - mark.left):.0f} "
        f"{place.length(mark.bottom - mark.top):.0f} {_hex(colour)} {place.length(thickness):.1f}"
    )
    return f"{text} {widens}" if widens else text


def _outlines(mark: _Mark, area: _Area) -> bool:
    """The mark runs round the area's edge: it is that shape's border, listed with it."""
    return (
        abs(mark.left - area.left) <= 8
        and abs(mark.right - area.right) <= 8
        and abs(mark.top - area.top) <= 8
        and abs(mark.bottom - area.bottom) <= 8
    )
