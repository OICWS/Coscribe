"""Change objects in the SVG page itself, proved by converting the page again: their frame, their
words and their colour."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from coscribe_pptx import convert_page
from coscribe_pptx.text_layout import line_profile
from lxml import etree

from .object_ids import bind_ids
from .svg_text import SVG, canonical, find_owners, parse

EDGES = ("left", "top", "width", "height")
Box = tuple[float, float, float, float]
_TAGS = ("text", "rect", "circle", "ellipse", "line", "image")
_COLOUR = {"p": "color", "x-shape": "background"}
_HEX = re.compile(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})", re.IGNORECASE)
# The card writes whole pixels for all four edges, also for the ones nobody dragged.
_ROUNDING = 0.5
# The section names six digits of a length.
_SAME = 0.02


@dataclass(frozen=True)
class Change:
    """One object, by its ID in the section, with its frame in section pixels."""

    key: str
    before: Box
    after: Box
    # All pieces of the text in order, when one of them changes.
    words: tuple[str, ...] | None = None
    colour: str | None = None
    is_text: bool = False

    @property
    def edges(self) -> tuple[str, ...]:
        return tuple(n for n, a, b in zip(EDGES, self.before, self.after, strict=True) if a != b)

    @property
    def resized(self) -> bool:
        return self.before[2:] != self.after[2:]


@dataclass(frozen=True)
class Changed:
    svg: str
    # The page as it is, with the IDs the edited page gives the objects it changes.
    labelled: str
    changes: tuple[Change, ...]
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


def _slots(element: etree._Element) -> Iterator[tuple[etree._Element, str]]:
    """Every place inside the element that can hold characters, in reading order."""
    yield element, "text"
    for child in element:
        yield from _slots(child)
        yield child, "tail"


def _pieces(element: etree._Element) -> list[tuple[etree._Element, str]]:
    return [(node, at) for node, at in _slots(element) if (getattr(node, at) or "").strip()]


def _read(element: etree._Element) -> tuple[str, ...]:
    return tuple(getattr(node, at) for node, at in _pieces(element))


def _plain(text: str) -> str:
    return " ".join(text.split())


def _edges_of(text: str) -> tuple[str, str]:
    bare = text.strip()
    start = text.index(bare)
    return text[:start], text[start + len(bare) :]


def _same_kind(old: str, new: str) -> bool:
    """Whether the compiler treats the new words as it did the old ones: a leading mark can make
    a list, and another script brings another font or direction."""
    if _edges_of(old) != _edges_of(new) or _plain(new) != new.strip():
        return False
    first = new.strip()[0]
    return (first.isalnum() or first == old.strip()[0]) and line_profile(old) == line_profile(new)


def _words(old: etree._Element, new: etree._Element) -> tuple[str, ...] | None:
    """The new pieces, or None when one cannot simply take the place of an old one. `new` is
    left with the old words."""
    before, after = _pieces(old), _pieces(new)
    texts = _read(new)
    if len(before) != len(after):
        return None
    for (was, at), (node, place), text in zip(before, after, texts, strict=True):
        previous = getattr(was, at)
        if text != previous and not _same_kind(previous, text):
            return None
        setattr(node, place, previous)
    return texts


def hex6(colour: str) -> str:
    """The six digits of a colour the card or the page wrote, or the text as it is."""
    digits = colour.lstrip("#").upper()
    return "".join(c * 2 for c in digits) if len(digits) == 3 else digits


def _colour(tag: str, style: dict[str, str], wanted: dict[str, str]) -> str | None:
    """Take the colour out of both styles. An empty string is no change, None is none we know."""
    name = _COLOUR.get(tag, "")
    old, new = style.pop(name, ""), wanted.pop(name, "")
    if hex6(old) == hex6(new):
        return ""
    return new if _HEX.fullmatch(new) else None


def _change(old: etree._Element, new: etree._Element) -> Change | None:
    """The change of an object, or None when it is more than a frame, words and a colour."""
    if old.tag not in ("p", "x-shape", "img"):
        return None
    style, wanted = _style(old), _style(new)
    before, asked = _box(style), _box(wanted)
    colour = _colour(old.tag, style, wanted)
    if before is None or asked is None or colour is None or style != wanted:
        return None
    left, top, width, height = (
        a if abs(a - b) <= _ROUNDING else b for a, b in zip(before, asked, strict=True)
    )
    after = (left, top, width, height)
    is_text = old.tag == "p"
    # A text's box follows from its words.
    if is_text and after[2:] != before[2:]:
        return None
    previous = _read(old)
    words = _words(old, new)
    new.set("style", old.get("style", ""))
    if words is None or canonical(old) != canonical(new):
        return None
    return Change(
        old.attrib["id"],
        before,
        after,
        words=words if words != previous else None,
        colour=colour or None,
        is_text=is_text,
    )


def _changes(before: etree._Element, after: etree._Element) -> list[Change] | None:
    if len(before) != len(after) or before.attrib != after.attrib:
        return None
    found = []
    for old, new in zip(before, after, strict=True):
        if canonical(old) == canonical(new):
            continue
        change = _change(old, new)
        if change is None:
            return None
        if change.edges or change.words or change.colour:
            found.append(change)
    return found


def _shift(leaf: etree._Element, names: tuple[str, ...], by: float) -> None:
    if by:
        for name in names:
            # Keep the precision used when inserting a text box. Rounding a
            # shifted baseline earlier can turn a 635 px top into 634.99999995
            # and make the next formatting selection look like a move.
            leaf.set(name, f"{float(leaf.get(name, '0')) + by:.14g}")


def _positioned(leaf: etree._Element, axis: str) -> Iterator[etree._Element]:
    """A line of a text can name a place of its own."""
    yield leaf
    yield from (line for line in leaf.iter(SVG + "tspan") if line.get(axis) is not None)


def _place(leaf: etree._Element, move: Change, scale: float) -> None:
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


def _write(leaf: etree._Element, change: Change, shown: tuple[str, ...]) -> bool:
    """Put the new words where the page has the old ones."""
    if change.colour:
        leaf.set("fill", change.colour)
    if change.words is None:
        return True
    places = _pieces(leaf)
    if [_plain(getattr(node, at)) for node, at in places] != [_plain(text) for text in shown]:
        return False
    for (node, at), old, new in zip(places, shown, change.words, strict=True):
        if old != new:
            before, after = _edges_of(getattr(node, at))
            setattr(node, at, before + new.strip() + after)
    return True


def _shown(old: etree._Element, new: etree._Element, change: Change) -> bool:
    """Whether the converted object is what was asked for. It is left as the old one, so that a
    comparison finds everything else."""
    if old.tag != new.tag:
        return False
    style, made = _style(old), _style(new)
    _box(style)
    box = _box(made)
    name = _COLOUR.get(old.tag, "")
    colour, painted = style.pop(name, ""), made.pop(name, "")
    if box is None or style != made or hex6(painted) != hex6(change.colour or colour):
        return False
    if any(
        abs(a - b) > _SAME
        for edge, a, b in zip(EDGES, box, change.after, strict=True)
        if edge != "width" or not change.words
    ):
        return False
    if change.words is not None:
        before, after = _pieces(old), _pieces(new)
        if [_plain(text) for text in _read(new)] != [_plain(text) for text in change.words]:
            return False
        for (was, at), (node, place) in zip(before, after, strict=True):
            setattr(node, place, getattr(was, at))
    new.set("style", old.get("style", ""))
    return True


def _anchored(old: etree._Element, new: etree._Element, change: Change) -> Change:
    """The left edge implied by the requested anchor and the measured new line.

    Keep the requested width here. The native writer checks the left-edge
    delta against this projection and measures text width independently.
    """
    if not change.words:
        return change
    fraction = {"center": 0.5, "right": 1.0}.get(_style(old).get("text-align", ""))
    measured = _box(_style(new))
    if fraction is None or measured is None:
        return change
    left, top, width, height = change.after
    expected = left + fraction * (width - measured[2])
    return replace(change, after=(expected, top, width, height))


def _proved(
    rendered: str, slide: str, before: etree._Element, changes: list[Change]
) -> tuple[Change, ...] | None:
    """Prove the requested edits, including any movement implied by text alignment.
    Everything else must match the original page.
    """
    actual = parse(rendered)
    bind_ids(actual, slide)
    if len(actual) != len(before):
        return None
    wanted = {change.key: change for change in changes}
    proved = []
    for old, new in zip(before, actual, strict=True):
        change = wanted.get(old.get("id", ""))
        if change is not None:
            change = _anchored(old, new, change)
            if not _shown(old, new, change):
                return None
            proved.append(change)
    if len(proved) != len(changes) or canonical(actual) != canonical(before):
        return None
    return tuple(proved)


def _content(element: etree._Element) -> list[bytes | str | None]:
    parts: list[bytes | str | None] = [element.text]
    for child in element:
        parts += [canonical(child), child.tail]
    return parts


def has_mixed_formats(original: str, submitted: str) -> bool:
    """Whether the card changed the words of a text that has more than one format, before or
    after. Its frame and its own style say nothing about the words."""
    before = {element.get("id"): element for element in parse(original)}
    return any(
        new.tag in ("p", "h1", "h2", "h3", "ul", "ol")
        and (old := before.get(new.get("id"))) is not None
        and _content(old) != _content(new)
        and any(True for part in (old, new) for _ in part.iter("span", "b", "i", "u"))
        for new in parse(submitted)
    )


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


def change_objects(
    page: Path, slide: str, original: str, submitted: str, resource_root: Path, scale: float
) -> Changed | None:
    """The page with what the card asks for, or None where only a conversion can say it."""
    before = parse(original)
    bind_ids(before, slide)
    changes = _changes(before, parse(submitted))
    if not changes:
        return None
    svg = parse(page.read_text(encoding="utf-8"))
    owners = find_owners(svg, page, slide, resource_root, before, tags=_TAGS)
    if owners is None or not {change.key for change in changes} <= owners.keys():
        return None
    occupied = {e.get("id") for e in svg.iter()}
    for change in changes:
        leaf = owners[change.key]
        if leaf.get("id") is None:
            if change.key in occupied:
                return None
            leaf.set("id", change.key)
    labelled = etree.tostring(svg, encoding="unicode")
    shown = {element.get("id"): _read(element) for element in before}
    try:
        for change in changes:
            _place(owners[change.key], change, scale)
            if not _write(owners[change.key], change, shown[change.key]):
                return None
        result = etree.tostring(svg, encoding="unicode")
        rendered, _ = convert_page(result, svg_dir=page.parent, resource_root=resource_root)
    except (ValueError, KeyError):
        # A length with a unit or a list of positions.
        return None
    proved = _proved(rendered, slide, before, changes)
    if proved is None:
        return None
    return Changed(result, labelled, proved, scale)
