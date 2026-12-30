"""Text set much smaller than the picture the page redraws.

Redrawing a picture as an editable slide, the model set labels at about two thirds of the size
MeasurePicture gave for them, so that they fit beside an icon in a box it drew a little small
(OfficeVal dev task 056: every step's label 17 to 19 px where the picture's are about 30). The
checks on a redrawn slide read font sizes, so the build compares each page's text with the
picture's own line of text at the same place and says where one is set much smaller.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from xml.etree import ElementTree as ET

from ..picture_measure import measured
from ..picture_reference import TextLine

PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_SVG = "{http://www.w3.org/2000/svg}"
# A page's text below this share of the picture's measured size is called out, and asked for
# _TARGET of it. The measure reads a little large (ink over 0.85 of the em), so a size set by eye
# a little under it passes; at 0.7 the model raised its labels just past the line, still small.
_SMALLER = 0.8
_TARGET = 0.9
_MOVE = r"{}\(\s*([-\d.eE]+)(?:[\s,]+([-\d.eE]+))?\s*\)"
_TRANSLATE, _SCALE = (re.compile(_MOVE.format(name)) for name in ("translate", "scale"))
_STYLE_SIZE = re.compile(r"(?:^|;)\s*font-size\s*:\s*([^;]+)")


def text_lines(path: Path, page_width: float, page_height: float) -> list[TextLine]:
    """The picture's lines of text, placed as MeasurePicture places them."""
    return list(measured(path, page_width, page_height).lines)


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
            f"{line.font_size:.0f} px (MeasurePicture): set it at about "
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
    """Each <text>'s first line: its words, font size and the box its letters take. The size is
    the one the deck gets: `style` wins over the attribute, a tspan's over its text's, and a
    group's scale applies."""
    out: list[tuple[str, float, tuple[float, float, float, float]]] = []

    def walk(elem: ET.Element, dx: float, dy: float, scale: float, inherited: float) -> None:
        transform = elem.get("transform") or ""
        if moved := _TRANSLATE.search(transform):
            dx += float(moved.group(1)) * scale
            dy += float(moved.group(2) or 0) * scale
        if scaled := _SCALE.search(transform):
            scale *= float(scaled.group(1))
        own = _font_size(elem, inherited)
        if elem.tag == f"{_SVG}text":
            runs = [(elem.text or "", own)]
            for t in elem:
                if t.get("dy") is None and t.get("y") is None:
                    runs += [(t.text or "", _font_size(t, own)), (t.tail or "", own)]
            words = "".join(run for run, _ in runs).strip()
            if words:
                size = max(runs, key=lambda run: len(run[0].strip()))[1] * scale
                x = _number(elem.get("x"), 0.0) * scale + dx
                y = _number(elem.get("y"), 0.0) * scale + dy
                wide = _ems(words) * size
                anchor = elem.get("text-anchor", "start")
                left = x - (wide / 2 if anchor == "middle" else wide if anchor == "end" else 0)
                out.append((words, size, (left, y - 0.88 * size, wide, size)))
            return
        for child in elem:
            walk(child, dx, dy, scale, own)

    walk(root, 0.0, 0.0, 1.0, 16.0)
    return out


def _font_size(elem: ET.Element, inherited: float) -> float:
    styled = _STYLE_SIZE.search(elem.get("style") or "")
    return _number(styled.group(1) if styled else elem.get("font-size"), inherited)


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
