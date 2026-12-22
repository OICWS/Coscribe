"""Where a slide's texts sit: what runs out of the box or card it is set in, and what stands above
the title.

PowerPoint clips nothing: a list that needs five lines in a card with room for four is drawn over
the card's edge. The text's height is worked out from its own font sizes and line breaks, so the
check needs no office program. A frame whose size comes from its layout is left out, since its
font size is not in the slide.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.oxml.simpletypes import ST_Coordinate

from ._placement import place_shapes
from .text_layout import NORMAL_LINE_HEIGHT, Font, Paragraph, Run, line_count, natural_width

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_EMU_PER_PT = 12700
_DEFAULT_INSETS = {"l": 91440, "r": 91440, "t": 45720, "b": 45720}
_LINE_EM = 1.2
# Faces whose single spacing is well above the others'.
_TALL_FACES = frozenset({"microsoft yahei", "微软雅黑", "microsoft yahei ui"})
# The part of the last line below its glyphs.
_LAST_LINE_SPARE_EM = 0.3
# Less than this share of a line past the edge is within the estimate's error, or touches only.
_SPILL_LINES = 0.35
# Shapes whose outline is close to their frame, so that leaving the frame is leaving the shape.
_CARDS = frozenset(
    {"rect", "roundRect", "round1Rect", "round2SameRect", "snip1Rect", "flowChartProcess"}
)
# A picture or panel this much of the slide is its background, not a card on it.
_BACKGROUND_SHARE = 0.6

# A label above a title: its frame may reach a little into the title's, and is close to it.
_LABEL_OVERLAP_EM, _LABEL_GAP_EM = 0.6, 2.0
_LABEL_SHARE = 0.7


@dataclass(frozen=True)
class Box:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def area(self) -> float:
        return (self.right - self.left) * (self.bottom - self.top)

    def holds(self, x: float, y: float) -> bool:
        return self.left <= x <= self.right and self.top <= y <= self.bottom


@dataclass(frozen=True)
class Spill:
    text: str
    sides: tuple[str, ...]
    lines: float  # how far past the edge, in lines of this text
    own_shape: bool


def spills(slide: Any, width: int, height: int) -> Iterator[Spill]:
    """Texts of the slide's XML (every shape placed in slide coordinates) whose lines leave the
    smallest card drawn behind them, or their own filled or outlined shape."""
    cards: list[Box] = []
    limit = _BACKGROUND_SHARE * width * height / _EMU_PER_PT**2
    for element in slide.iter(f"{_P}sp", f"{_P}pic"):
        box = _frame(element)
        if box is None:
            continue
        own = _is_card(element) and box.area < limit
        text = _text_box(element, box)
        if text is not None:
            ink, line, words, middle = text
            behind = [c for c in cards if c.holds(*middle)]
            card = box if own else min(behind, key=lambda c: c.area, default=None)
            if card is not None:
                past = {
                    "top": card.top - ink.top,
                    "bottom": ink.bottom - card.bottom,
                    "left": card.left - ink.left,
                    "right": ink.right - card.right,
                }
                sides = tuple(side for side, by in past.items() if by > _SPILL_LINES * line)
                if sides:
                    yield Spill(words, sides, max(past.values()) / line, own)
        if own:
            cards.append(box)


def _points(value: str) -> float:
    """A length, which a file may give in EMU or with a unit ("0.1in")."""
    emu = ST_Coordinate.convert_from_xml(value)  # type: ignore[no-untyped-call]
    return float(emu) / _EMU_PER_PT


def _share(value: str) -> float:
    """A share, which a file may give in thousandths of a percent or as "80%"."""
    return float(value[:-1]) / 100 if value.endswith("%") else int(value) / 100000


def _frame(element: Any) -> Box | None:
    xfrm = element.find(f"{_P}spPr/{_A}xfrm")
    off = xfrm.find(f"{_A}off") if xfrm is not None else None
    ext = xfrm.find(f"{_A}ext") if xfrm is not None else None
    if off is None or ext is None or xfrm.get("rot", "0") != "0":
        return None
    left, top = _points(off.get("x")), _points(off.get("y"))
    right = left + _points(ext.get("cx"))
    return Box(left, top, right, top + _points(ext.get("cy")))


def _is_card(element: Any) -> bool:
    if element.tag == f"{_P}pic":
        return True
    props = element.find(f"{_P}spPr")
    geometry = props.find(f"{_A}prstGeom")
    if geometry is None or geometry.get("prst") not in _CARDS:
        return False
    filled = any(props.find(f"{_A}{kind}") is not None for kind in ("solidFill", "gradFill"))
    line = props.find(f"{_A}ln")
    return filled or (line is not None and line.find(f"{_A}solidFill") is not None)


def _text_box(element: Any, box: Box) -> tuple[Box, float, str, tuple[float, float]] | None:
    """Where the text's lines are, one line's height, its words, and the middle of the line it
    grows from, which is inside its card even when the rest is not."""
    body = element.find(f"{_P}txBody")
    props = body.find(f"{_A}bodyPr") if body is not None else None
    if props is None or props.get("vert", "horz") != "horz" or props.get("numCol", "1") != "1":
        return None
    fit = props.find(f"{_A}normAutofit")
    scale = _share(fit.get("fontScale", "100%")) if fit is not None else 1.0
    tighter = _share(fit.get("lnSpcReduction", "0%")) if fit is not None else 0.0
    inset = {
        side: _points(props.get(f"{side}Ins", str(default)))
        for side, default in _DEFAULT_INSETS.items()
    }
    left, right = box.left + inset["l"], box.right - inset["r"]
    wraps = props.get("wrap", "square") != "none"
    tall, wide, size, line, first_wide = 0.0, 0.0, 0.0, 0.0, 0.0
    first_align = "l"
    words: list[str] = []
    for node in body.findall(f"{_A}p"):
        paragraph = _paragraph(node, scale)
        if paragraph is None:
            return None
        # A blank paragraph with no size of its own is as tall as the one before it.
        size = paragraph.size or size
        if wraps and right - left - paragraph.indent < size / 2:
            return None  # no room for one character: there are no line breaks to work out
        line = size * (NORMAL_LINE_HEIGHT if _tall(paragraph) else _LINE_EM)
        across = natural_width(paragraph)
        lines = line_count(paragraph, right - left) if wraps else 1
        lines = max(lines, 1 + sum(run.text.count("\n") for run in paragraph.runs))
        wide = max(wide, min(across, right - left) if wraps else across)
        tall += paragraph.space_before if tall else 0.0
        tall += lines * _line_height(node, line, tighter)
        text = "".join(run.text for run in paragraph.runs).strip()
        if text and not words:
            style = node.find(f"{_A}pPr")
            first_align = style.get("algn", "l") if style is not None else "l"
            first_wide = min(across, right - left) if wraps else across
        words += [text] if text else []
    if not words:
        return None
    middle = (box.top + inset["t"] + box.bottom - inset["b"]) / 2
    top = {"ctr": middle - tall / 2, "b": box.bottom - inset["b"] - tall}.get(
        props.get("anchor", "t"), box.top + inset["t"]
    )
    start = {"ctr": (left + right - wide) / 2, "r": right - wide}.get(first_align, left)
    ink = Box(start, top, start + wide, top + tall - _LAST_LINE_SPARE_EM * size)
    middle_y = {"ctr": middle, "b": ink.bottom - size / 2}.get(
        props.get("anchor", "t"), top + size / 2
    )
    return ink, line, " ".join(words), (start + first_wide / 2, middle_y)


def _tall(paragraph: Paragraph) -> bool:
    return any(run.font.family.lower() in _TALL_FACES for run in paragraph.runs)


def _paragraph(node: Any, scale: float) -> Paragraph | None:
    """None when a run leaves its size to the layout or the theme."""
    props = node.find(f"{_A}pPr")
    runs: list[Run] = []
    sizes: list[float] = []
    for child in node:
        if child.tag == f"{_A}br" and runs:
            runs.append(Run("\n", runs[-1].font))
        if child.tag not in (f"{_A}r", f"{_A}fld"):
            continue
        style = child.find(f"{_A}rPr")
        if style is None or not style.get("sz"):
            return None
        size = int(style.get("sz")) / 100 * scale
        latin = style.find(f"{_A}latin")
        font = Font(
            latin.get("typeface", "") if latin is not None else "",
            size,
            bold=style.get("b") in ("1", "true"),
        )
        text = "".join(t.text or "" for t in child.iter(f"{_A}t"))
        runs.append(Run(text, font))
        sizes.append(size)
    if not sizes:
        end = node.find(f"{_A}endParaRPr")
        sizes = [int(end.get("sz")) / 100 * scale] if end is not None and end.get("sz") else [0.0]
    indent = _points(props.get("marL", "0")) if props is not None else 0.0
    points = props.find(f"{_A}spcBef/{_A}spcPts") if props is not None else None
    before = int(points.get("val")) / 100 if points is not None else 0.0
    return Paragraph(runs, max(sizes), indent=indent, space_before=before)


def _line_height(node: Any, single: float, tighter: float) -> float:
    spacing = node.find(f"{_A}pPr/{_A}lnSpc")
    points = spacing.find(f"{_A}spcPts") if spacing is not None else None
    if points is not None:
        return int(points.get("val")) / 100
    share = spacing.find(f"{_A}spcPct") if spacing is not None else None
    if share is None:
        return single * (1 - tighter)
    return single * (_share(share.get("val")) - tighter)


def labels_above_titles(path: Path) -> list[tuple[int, str, str]]:
    """Each slide with a small line above its title: its number, the line and the title."""
    found = []
    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        place_shapes(slide)
        label = _label_above_title(slide._element)
        if label:
            found.append((number, *label))
    return found


def _label_above_title(slide: Any) -> tuple[str, str] | None:
    """The small line set right above the slide's title and the title's words, on a slide whose
    shapes are placed in slide coordinates. Without a title placeholder the title is the largest
    text of the slide's upper half, as a deck written by a script has it."""
    texts = []
    title = None
    for element in slide.iter(f"{_P}sp"):
        box = _frame(element)
        words = " ".join("".join(t.text or "" for t in element.iter(f"{_A}t")).split())
        if box is None or not words:
            continue
        sizes = [int(r.get("sz")) / 100 for r in element.iter(f"{_A}rPr") if r.get("sz")]
        texts.append((box, words, max(sizes, default=0.0)))
        placeholder = element.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
        if placeholder is not None and placeholder.get("type") in ("title", "ctrTitle"):
            title = texts[-1]
    if title is None:
        title = max(texts, key=lambda t: t[2], default=None)
    if title is None:
        return None
    box, words, size = title
    # A placeholder can take its size from the layout; its text is then large by design.
    size = size or 28.0
    for other, label, label_size in texts:
        near = 0 <= box.top + _LABEL_OVERLAP_EM * size - other.bottom <= _LABEL_GAP_EM * size
        beside = min(box.right, other.right) - max(box.left, other.left) > 0
        if near and beside and other.top < box.top and 0 < label_size <= _LABEL_SHARE * size:
            return label, words
    return None
