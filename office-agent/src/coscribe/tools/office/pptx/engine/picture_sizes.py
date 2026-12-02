"""Text set much smaller than the picture the page redraws.

Redrawing a picture as an editable slide, the model set labels at about two thirds of the size
measure_picture gave for them, so that they fit beside an icon in a box it drew a little small
(OfficeVal dev task 056: every step's label 17 to 19 px where the picture's are about 30). The
checks on a redrawn slide read font sizes, so the build compares each page's text with the
picture's own line of text at the same place and says where one is set much smaller.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

from ..picture_measure import measured

PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_SVG = "{http://www.w3.org/2000/svg}"
# A page's text below this share of the picture's measured size is called out, and asked for
# _TARGET of it. The measure reads a little large (ink over 0.85 of the em), so a size set by eye
# a little under it passes; at 0.7 the model raised its labels just past the line, still small.
_SMALLER = 0.8
_TARGET = 0.9
_TRANSLATE = re.compile(r"translate\(\s*([-\d.eE]+)(?:[\s,]+([-\d.eE]+))?\s*\)")


@dataclass(frozen=True)
class TextLine:
    """A line of text in the picture, in the page's coordinates: its ink's box, and how many
    separate marks it is made of (one mark is a symbol or a stray, not a line of text)."""

    x: float
    y: float
    width: float
    height: float
    marks: int

    @property
    def font_size(self) -> float:
        # Chinese ink fills about 0.85 of the em, as measure_picture reckons it.
        return self.height / 0.85


def text_lines(path: Path, page_width: float, page_height: float) -> list[TextLine]:
    """The picture's lines of text, placed as measure_picture places them."""
    found = measured(path, page_width, page_height)
    place = found.place
    return [
        TextLine(
            *place.point(m.left, m.top),
            place.length(m.right - m.left),
            place.length(m.bottom - m.top),
            parts,
        )
        for m, _colour, parts in found.texts
    ]


def smaller_than_picture(
    pictures: Sequence[Path], pages: Sequence[tuple[str, str]]
) -> dict[str, list[str]]:
    """Warnings per page name. Pages are paired with pictures in order, so only when there is
    one picture per page (or one of each)."""
    pictures = [p for p in pictures if p.suffix.lower() in PICTURES]
    if not pictures or len(pictures) != len(pages):
        return {}
    found: dict[str, list[str]] = {}
    for picture, (name, source) in zip(pictures, pages, strict=True):
        try:
            root = ET.fromstring(source)
            width, height = _view_size(root)
            measured = [line for line in text_lines(picture, width, height) if line.marks > 1]
        except Exception:  # an unreadable picture or page is reported elsewhere, not here
            continue
        matched = [
            (text, size, line)
            for text, size, box in _page_texts(root)
            if (line := _beneath(box, _ems(text), measured)) is not None
        ]
        if not matched:
            continue
        # A label drawn beside an icon can be measured with the icon as one taller line.
        usual = sorted(line.font_size for _, _, line in matched)[len(matched) // 2]
        warnings = [
            f"text {text[:24]!r} is set at {size:g} px, where the picture's text is about "
            f"{line.font_size:.0f} px (measure_picture): set it at about "
            f"{_TARGET * line.font_size:.0f} px and give it the room it takes"
            for text, size, line in matched
            if size < _SMALLER * _em_share(text) * line.font_size and line.font_size <= 1.5 * usual
        ]
        if warnings:
            found[name] = warnings
    return found


def _view_size(root: ET.Element) -> tuple[float, float]:
    box = (root.get("viewBox") or "0 0 1280 720").replace(",", " ").split()
    return float(box[2]), float(box[3])


def _page_texts(
    root: ET.Element,
) -> list[tuple[str, float, tuple[float, float, float, float]]]:
    """Each <text>'s first line: its words, font size and the box its letters take."""
    out: list[tuple[str, float, tuple[float, float, float, float]]] = []

    def walk(elem: ET.Element, dx: float, dy: float, size: float) -> None:
        moved = _TRANSLATE.search(elem.get("transform") or "")
        if moved:
            dx += float(moved.group(1))
            dy += float(moved.group(2) or 0)
        size = _number(elem.get("font-size"), size)
        if elem.tag == f"{_SVG}text":
            words = (elem.text or "") + "".join(
                (t.text or "") for t in elem if t.get("dy") is None and t.get("y") is None
            )
            words = words.strip()
            if words:
                x = _number(elem.get("x"), 0.0) + dx
                y = _number(elem.get("y"), 0.0) + dy
                wide = _ems(words) * size
                anchor = elem.get("text-anchor", "start")
                left = x - (wide / 2 if anchor == "middle" else wide if anchor == "end" else 0)
                out.append((words, size, (left, y - 0.88 * size, wide, size)))
            return
        for child in elem:
            walk(child, dx, dy, size)

    walk(root, 0.0, 0.0, 16.0)
    return out


def _em_share(words: str) -> float:
    """Latin ink from a capital's top to a descender's foot is nearly the whole em, so its line
    reads larger than the same size in Chinese, whose ink the measure takes as 0.85 of it."""
    chinese = sum(1 for ch in words if ord(ch) > 0x2E80)
    return 1.0 if chinese * 2 >= len(words.replace(" ", "")) else 0.85


def _ems(words: str) -> float:
    """How many ems wide a line is: a Chinese character one, a Latin letter about half."""
    return sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in words)


def _beneath(
    box: tuple[float, float, float, float], ems: float, lines: list[TextLine]
) -> TextLine | None:
    """The picture's line of text this text sits on: overlapping it in both directions, and as
    wide as these words at the picture's size (so a label beside an icon is not matched with the
    icon and the label together, nor a word with a longer line)."""
    left, top, width, height = box
    best, overlap = None, 0.0
    for line in lines:
        across = min(top + height, line.y + line.height) - max(top, line.y)
        along = min(left + width, line.x + line.width) - max(left, line.x)
        if across < 0.5 * min(height, line.height) or along < 0.5 * min(width, line.width):
            continue
        if not 0.5 <= line.width / (ems * line.font_size) <= 2:
            continue
        if along > overlap:
            best, overlap = line, along
    return best


def _number(value: str | None, default: float) -> float:
    try:
        return float(re.sub(r"px$", "", value.strip())) if value else default
    except ValueError:
        return default
