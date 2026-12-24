"""Move or resize objects in the SVG page itself, proved by converting the page again."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from coscribe_pptx import convert_page
from lxml import etree

from .object_ids import bind_ids
from .svg_text import SVG, canonical, find_owners, parse

EDGES = ("left", "top", "width", "height")
Box = tuple[float, float, float, float]
_TAGS = ("text", "rect", "circle", "ellipse", "line", "image")
# The card writes whole pixels for all four edges, also for the ones nobody dragged.
_ROUNDING = 0.5
# The section names six digits of a length.
_SAME = 0.02


@dataclass(frozen=True)
class Move:
    """One object, by its ID in the section, with its frame in section pixels."""

    key: str
    before: Box
    after: Box

    @property
    def edges(self) -> tuple[str, ...]:
        return tuple(n for n, a, b in zip(EDGES, self.before, self.after, strict=True) if a != b)

    @property
    def resized(self) -> bool:
        return self.before[2:] != self.after[2:]


@dataclass(frozen=True)
class Moved:
    svg: str
    # The page as it is, with the IDs the edited page gives the objects it moves.
    labelled: str
    moves: tuple[Move, ...]
    # Section pixels for one pixel of the page.
    scale: float


def _style(element: etree._Element) -> dict[str, str]:
    pairs = (part.partition(":") for part in element.get("style", "").split(";") if part.strip())
    return {name.strip().lower(): value.strip() for name, _, value in pairs}


def _box(style: dict[str, str]) -> Box | None:
    try:
        values = [style.pop(name) for name in EDGES]
        if not all(value.endswith("px") for value in values):
            return None
        left, top, width, height = (float(value[:-2]) for value in values)
    except (KeyError, ValueError):
        return None
    return left, top, width, height


def _move(old: etree._Element, new: etree._Element) -> Move | None:
    """The change of a frame, or None when anything else about the object differs."""
    style, wanted = _style(old), _style(new)
    before, asked = _box(style), _box(wanted)
    if before is None or asked is None or style != wanted or old.tag not in ("p", "x-shape", "img"):
        return None
    left, top, width, height = (
        a if abs(a - b) <= _ROUNDING else b for a, b in zip(before, asked, strict=True)
    )
    after = (left, top, width, height)
    # A text's box follows from its words.
    if old.tag == "p" and after[2:] != before[2:]:
        return None
    new.set("style", old.get("style", ""))
    if canonical(old) != canonical(new):
        return None
    return Move(old.attrib["id"], before, after)


def _moves(before: etree._Element, after: etree._Element) -> list[Move] | None:
    if len(before) != len(after) or before.attrib != after.attrib:
        return None
    found = []
    for old, new in zip(before, after, strict=True):
        if canonical(old) == canonical(new):
            continue
        move = _move(old, new)
        if move is None:
            return None
        if move.edges:
            found.append(move)
    return found


def _shift(leaf: etree._Element, names: tuple[str, ...], by: float) -> None:
    if by:
        for name in names:
            leaf.set(name, f"{float(leaf.get(name, '0')) + by:.10g}")


def _positioned(leaf: etree._Element, axis: str) -> Iterator[etree._Element]:
    """A line of a text can name a place of its own."""
    yield leaf
    yield from (line for line in leaf.iter(SVG + "tspan") if line.get(axis) is not None)


def _place(leaf: etree._Element, move: Move, scale: float) -> None:
    """Write the frame into the leaf's own attributes. The converted page decides whether that
    was right."""
    (x, y, w, h), (x2, y2, w2, h2) = (
        tuple(v / scale for v in box) for box in (move.before, move.after)
    )
    tag = etree.QName(leaf).localname
    if tag == "text":
        for axis, by in (("x", x2 - x), ("y", y2 - y)):
            for line in _positioned(leaf, axis):
                _shift(line, (axis,), by)
    elif tag in ("rect", "image"):
        for name, by in (("x", x2 - x), ("y", y2 - y), ("width", w2 - w), ("height", h2 - h)):
            _shift(leaf, (name,), by)
    elif tag == "line":
        # The start of each edge moves by one amount and its end by another.
        for names, start, end in ((("x1", "x2"), x2 - x, w2 - w), (("y1", "y2"), y2 - y, h2 - h)):
            low, high = sorted(names, key=lambda name: float(leaf.get(name, "0")))
            _shift(leaf, (low,), start)
            _shift(leaf, (high,), start + end)
    else:
        _shift(leaf, ("cx",), x2 + w2 / 2 - x - w / 2)
        _shift(leaf, ("cy",), y2 + h2 / 2 - y - h / 2)
        if tag == "ellipse":
            _shift(leaf, ("rx",), (w2 - w) / 2)
            _shift(leaf, ("ry",), (h2 - h) / 2)
        elif w2 == h2:
            _shift(leaf, ("r",), (w2 - w) / 2)
        else:
            leaf.tag = SVG + "ellipse"
            leaf.attrib.pop("r")
            leaf.set("rx", f"{w2 / 2:.10g}")
            leaf.set("ry", f"{h2 / 2:.10g}")


def _proved(rendered: str, slide: str, before: etree._Element, moves: list[Move]) -> bool:
    """The converted page shows every moved object where it was asked for, and nothing else
    about the page differs."""
    actual = parse(rendered)
    bind_ids(actual, slide)
    if len(actual) != len(before):
        return False
    wanted = {move.key: move.after for move in moves}
    for old, new in zip(before, actual, strict=True):
        after = wanted.get(old.get("id", ""))
        if after is None:
            continue
        style, made = _style(old), _style(new)
        _box(style)
        box = _box(made)
        if (
            box is None
            or style != made
            or any(abs(a - b) > _SAME for a, b in zip(box, after, strict=True))
        ):
            return False
        new.set("style", old.get("style", ""))
    return canonical(actual) == canonical(before)


def marked_line(svg: str, key: str) -> str | None:
    """The page with this one line drawn thicker, to see which shape it becomes."""
    root = parse(svg)
    found = [e for e in root.iter(SVG + "line") if e.get("id") == key]
    if len(found) != 1:
        return None
    found[0].set("stroke-width", f"{float(found[0].get('stroke-width', '1')) + 1:g}")
    marked: str = etree.tostring(root, encoding="unicode")
    return marked


def page_width(svg: str) -> float:
    return float(parse(svg).get("viewBox", "").replace(",", " ").split()[2])


def move_objects(
    page: Path, slide: str, original: str, submitted: str, resource_root: Path, scale: float
) -> Moved | None:
    """The page with the frames the card asks for, or None where only a conversion can say them."""
    before = parse(original)
    bind_ids(before, slide)
    moves = _moves(before, parse(submitted))
    if not moves:
        return None
    svg = parse(page.read_text(encoding="utf-8"))
    owners = find_owners(svg, page, slide, resource_root, before, tags=_TAGS)
    if owners is None or not {move.key for move in moves} <= owners.keys():
        return None
    occupied = {e.get("id") for e in svg.iter()}
    for move in moves:
        leaf = owners[move.key]
        if leaf.get("id") is None:
            if move.key in occupied:
                return None
            leaf.set("id", move.key)
    labelled = etree.tostring(svg, encoding="unicode")
    try:
        for move in moves:
            _place(owners[move.key], move, scale)
        result = etree.tostring(svg, encoding="unicode")
        rendered, _ = convert_page(result, svg_dir=page.parent, resource_root=resource_root)
    except (ValueError, KeyError):
        # A length with a unit or a list of positions.
        return None
    if not _proved(rendered, slide, before, moves):
        return None
    return Moved(result, labelled, tuple(moves), scale)
