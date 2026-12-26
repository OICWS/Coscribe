"""Check a compiled deck for what the converter cannot refuse but a reader would see.

The compiler reports what it could not convert. These checks look at what it did convert, in the
coordinates PowerPoint will use: the emitter has already measured every text line with the
metrics of its font, so a text frame's box tells where its glyphs are. Errors are defects to
repair (text past the page edge, text drawn over text, text that cannot be read); warnings are
for the model to judge (faint text, a number no source file has, which may be a sum it computed).

The thresholds were set on 130 pages written by a model in the research behind decision 0010
(`docs/assessments/2026-10-13-office-route.md`), against their renders: each flags the pages a
person would fix and leaves the ones the judges rated best alone.
"""

from __future__ import annotations

import copy
import math
import re
import unicodedata
from collections.abc import Iterator, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, NamedTuple

from coscribe_ooxml import ooxml_errors
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml

from ._native_svg.svg_to_pptx.drawingml.utils import (
    estimate_text_cluster_widths,
    estimate_text_width,
)
from ._placement import place_shapes
from .compiler import EMU_PER_PX, CompileReport, PageReport
from .slide_text import read_chart, walk
from .text_fit import spills

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_DRAWN = (f"{_P}sp", f"{_P}pic", f"{_P}cxnSp")
_EMU_PER_PT = 12700
# A slide is checked in the px its source was written in: 1/96 in for an SVG page, 1/144 in for
# a 1920-wide section, so a finding names the coordinates the source has.
_UNIT: ContextVar[float] = ContextVar("emu_per_px", default=EMU_PER_PX)
# A crossing smaller than this is anti-aliasing, not a defect anyone can see.
_TOLERANCE_PX = 2.0
# A text frame is larger than its glyphs. Vertically it runs from about 0.97 em above the
# baseline to 0.55 em below, while glyphs stay within 0.8 em above (CJK ideographs; capitals and
# digits 0.75 em) and 0.15 em below. Horizontally the emitter adds headroom to the measured
# advance, about a sixth of the width in the decks measured, on the side the line grows towards.
# Without these a large number and the unit beside it, or a label under it, collide as boxes but
# not as glyphs.
_INK_TOP_EM, _INK_BOTTOM_EM = 0.17, 0.40
_INK_WIDTH = 1 / 1.2
# Glyphs of two texts sharing less than this share of the smaller one's height only touch.
_OVERLAP_SHARE = 0.2
# WCAG's 3:1 (its minimum for large text) for all text: 4.5:1 flags the light grey captions of
# decks the judges rated best. Below 1.5:1 nobody can read it (white on white): an error.
_MIN_CONTRAST = 3.0
_UNREADABLE = 1.5
_WATERMARK_CHARS = 3
# A page with many faint texts gets one line naming the worst, not one line each.
_LISTED = 4
# A page number, a month or a day is not a claim about the world.
_SMALL_INTEGER = 31
# A count in one unit is written in another on a page: 261.5 万 as 2.615 million or 2,615,000,
# so a number is known when the sources have it as written or by value.
_MAGNITUDES = {
    "万亿": 10**12,
    "千万": 10**7,
    "百万": 10**6,
    "亿": 10**8,
    "万": 10**4,
    "千": 10**3,
    "trillion": 10**12,
    "billion": 10**9,
    "million": 10**6,
    "thousand": 10**3,
    "bn": 10**9,
    "mn": 10**6,
}
# A power of ten from a thousand up in brackets, as a page names the unit an axis or column counts.
_UNIT_LABEL = re.compile(r"[(（][^()（）\d]*\b10(?:,?000)+\b[^()（）\d]*[)）]")
# A one-letter abbreviation counts only right after the digits (2.615m, 267k), not as a word.
_LETTERS = {"k": 10**3, "m": 10**6, "b": 10**9}
_VALUE = re.compile(
    r"(\d+(?:\.\d+)?)(?:\s*(" + "|".join(sorted(_MAGNITUDES, key=len, reverse=True)) + ")"
    r"|([kmb])(?![a-z]))?",
    re.IGNORECASE,
)
# What stands right before a number: the character before, the space between, and a sign.
_BEFORE_NUMBER = re.compile(r"(\S?)(\s*)([-−–+±~(]?)[$€£¥]?$")
_SIGN_FOLLOWS = ":=|,;(、。$€£¥"
# After a figure or its unit a hyphen can stand for "to": 5万-10万, 2019年-2023年, 10 -20.
_RANGE_FOLLOWS = "%)年月日号万亿千元"
# The schema forbids `xml:space` on a text run, which the emitter writes to keep a run's edge
# spaces; PowerPoint accepts it (the part 1 deck that opened without a repair prompt on Windows
# has it), so it is removed from the copy that is validated.
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_OLD_STYLE_FIGURES = {"georgia"}
_FIGURES = re.compile(r"\d.*\d")
_SCHEMA_PREFIX = re.compile(r"^.*?ERROR:SCHEMASV:\w+: ")
# PowerPoint's default cell margins (0.1 in left and right, 0.05 in top and bottom, in pt) and
# the line height it gives a cell's text.
_CELL_MARGIN_X, _CELL_MARGIN_Y, _CELL_LINE = 7.2, 3.6, 1.2


@dataclass(frozen=True)
class _Box:
    left: float
    top: float
    right: float
    bottom: float

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x <= self.right and self.top <= y <= self.bottom


@dataclass(frozen=True)
class _Text:
    text: str
    ink: _Box
    # The lowest contrast of its runs against what is drawn behind it; None over a picture.
    contrast: float | None
    colour: str
    behind: str | None
    unverified: bool = False
    checked_text: str = ""
    line: _Box | None = None


class _Known(NamedTuple):
    """The numbers of the source files, and the signs each value has there."""

    numbers: set[str | Decimal]
    signs: dict[Decimal, set[int]]


def check_deck(
    report: CompileReport,
    sources: Sequence[str] | None = None,
    *,
    measured_lines: bool = True,
    emu_per_px: float | Sequence[float] = EMU_PER_PX,
) -> None:
    """Add each page's findings to its page report, in the page's px: `emu_per_px` is one unit
    for the deck or one per page.

    Set `measured_lines` to False for saved decks without the compiler's line measurements.
    `sources` are the texts the deck was made from; without them the number check is skipped,
    since every number would look invented."""
    prs = Presentation(str(report.path))
    source = "\n".join(sources) if sources is not None else None
    known = _Known(known_numbers(source), _signs(source)) if source is not None else None
    units = [emu_per_px] * len(report.pages) if isinstance(emu_per_px, int | float) else emu_per_px
    for page, slide, unit in zip(report.pages, prs.slides, units, strict=True):
        token = _UNIT.set(unit)
        try:
            _check(prs, page, slide, known, measured_lines)
        finally:
            _UNIT.reset(token)


def _check(
    prs: Any, page: PageReport, slide: Any, known: _Known | None, measured_lines: bool
) -> None:
    # The compiler always sets the slide size, so neither is None here.
    width, height = _px(prs.slide_width or 0), _px(prs.slide_height or 0)
    page.errors.extend(_schema(slide._element))
    # Layout advice below can be fixed after a save. Lost objects or invalid XML cannot.
    page.unsafe_to_publish = len(page.errors) > page.layout_errors
    # Check the original XML before resolving geometry on this private copy.
    place_shapes(slide)
    texts = _texts(slide._element, _background(slide), measured_lines)
    page.errors.extend(_outside(texts, width, height))
    (page.errors if measured_lines else page.warnings).extend(_overlaps(texts, measured_lines))
    page.errors.extend(_grown_tables(slide._element, texts, height))
    page.warnings.extend(_spilled(slide._element, prs))
    unreadable, faint = _contrast(texts)
    page.errors.extend(unreadable)
    page.warnings.extend(faint)
    page.warnings.extend(_old_style_figures(slide._element))
    try:
        page.warnings.extend(_old_style_chart_figures(slide))
    except (AttributeError, KeyError, ValueError):
        # A dangling chart link must not abort checks of the rest of the deck.
        page.errors.append("Cannot read a chart linked from this slide.")
    if known is not None:
        shown = texts + _data(slide)
        page.warnings.extend(_unknown_numbers(shown, known.numbers))
        page.warnings.extend(_other_signs(shown, known.signs))


def _old_style_figures(slide: Any) -> Iterator[str]:
    """Figures set in a face whose digits are old-style by default: they rise above and drop
    below the line, so amounts set in them look misaligned."""
    for element in slide.iter(*_DRAWN, f"{_P}graphicFrame"):
        for run in element.iter(f"{_A}r"):
            latin = run.find(f"{_A}rPr/{_A}latin")
            face = latin.get("typeface", "") if latin is not None else ""
            words = "".join(t.text or "" for t in run.iter(f"{_A}t"))
            if face.lower() in _OLD_STYLE_FIGURES and _FIGURES.search(words):
                yield (
                    f"{_quote(words.strip())} sets its figures in {face}, whose digits rise and "
                    "drop (old-style figures), so the numbers look misaligned: set figures in "
                    "Cambria, Times New Roman or a sans face"
                )
                break


def _old_style_chart_figures(slide: Any) -> Iterator[str]:
    """A chart's text is its axis numbers and data labels, so a chart set in such a face always
    shows figures in it. Its fonts are in the chart's own part, not the slide."""
    for shape in walk(slide.shapes):
        if not getattr(shape, "has_chart", False):
            continue
        faces = {
            latin.get("typeface", "")
            for latin in shape.chart._chartSpace.iter(f"{_A}latin")
            if latin.get("typeface", "").lower() in _OLD_STYLE_FIGURES
        }
        for face in sorted(faces):
            yield (
                f"a chart sets its numbers in {face}, whose digits rise and drop (old-style "
                "figures), so they look misaligned: give the chart Cambria, Times New Roman "
                "or a sans face"
            )


def _schema(slide: Any) -> Iterator[str]:
    """What PowerPoint's schema rejects on the slide: a file with such XML can open with a
    repair prompt or not at all, so it is an error even when LibreOffice renders it."""
    checked = copy.deepcopy(slide)
    for run in checked.iter(f"{_A}t"):
        run.attrib.pop(_XML_SPACE, None)
    for error in ooxml_errors(checked)[:_LISTED]:
        yield f"the slide breaks PowerPoint's file format: {_SCHEMA_PREFIX.sub('', error)}"


def _texts(slide: Any, background: str | None, measured_lines: bool) -> list[_Text]:
    """The slide's text frames, with what is painted behind each. Drawing order is document
    order, and the compiler writes each group with its child frame equal to its own, so every
    offset is already a position on the slide."""
    painted: list[tuple[_Box, Any]] = []
    texts: list[_Text] = []
    for element in slide.iter(*_DRAWN):
        box = _box(element)
        if box is None:
            continue
        text = "".join(t.text or "" for t in element.iter(f"{_A}t")).strip()
        if text:
            behind = _backing(box, background, painted, element)
            checked = text
            partial = False
            if behind is None:
                for area, words in _footprints(element, box):
                    behind = _backing(area, background, painted, element)
                    if behind is not None:
                        checked, partial = words, words != text
                        break
            colours = [_effective(c, behind) for c in _run_colours(element)]
            contrast, colour = None, ""
            if behind is not None and colours:
                contrast, colour = min((_contrast_ratio(c, behind), c) for c in colours)
            texts.append(
                _Text(
                    text,
                    _ink(element, box),
                    contrast,
                    colour,
                    behind,
                    partial or behind is None,
                    checked,
                    None if measured_lines else _single_line(element, box),
                )
            )
        painted.append((box, element))
    return texts


def _backing(
    area: _Box, background: str | None, painted: list[tuple[_Box, Any]], element: Any
) -> str | None:
    """A later opaque layer can restore certainty after a partial cover or a picture."""
    behind = background
    for box, shape in painted:
        if (
            box.right <= area.left
            or area.right <= box.left
            or box.bottom <= area.top
            or area.bottom <= box.top
        ):
            continue
        colour = _paint_over(behind, shape, area)
        if colour != behind:
            covers = box.contains(area.left, area.top) and box.contains(area.right, area.bottom)
            behind = colour if covers else None
    return _paint_over(behind, element, area)


def _footprints(element: Any, box: _Box) -> Iterator[tuple[_Box, str]]:
    """Narrow a mixed frame only for a simple horizontal line with known alignment.
    If the line crosses a boundary, its anchored first word can still prove a failure.
    """
    body = element.find(f"{_P}txBody")
    if body is None or len(body.findall(f"{_A}p")) != 1:
        return
    props = body.find(f"{_A}bodyPr")
    runs = body.findall(f"{_A}p/{_A}r")
    xfrm = element.find(f"{_P}spPr/{_A}xfrm")
    if (
        props is None
        or len(runs) != 1
        or body.find(f".//{_A}br") is not None
        or props.get("vert", "horz") != "horz"
        or props.get("rot", "0") != "0"
        or (xfrm is not None and xfrm.get("rot", "0") != "0")
    ):
        return
    para = body.find(f"{_A}p/{_A}pPr")
    align = para.get("algn", "l") if para is not None else "l"
    if para is not None and any(para.get(k) for k in ("marL", "marR", "indent", "rtl")):
        return
    run = runs[0].find(f"{_A}rPr")
    if run is None or not run.get("sz") or run.get("spc"):
        return
    text = _cell_text(runs[0])
    if not text.strip() or align not in ("l", "ctr", "r"):
        return
    em = int(run.get("sz")) / 100 * _px_per_pt()
    latin = run.find(f"{_A}latin")
    family = latin.get("typeface") if latin is not None else None
    left = box.left + _px(props.get("lIns", 91440))
    right = box.right - _px(props.get("rIns", 91440))
    top = box.top + _px(props.get("tIns", 45720))
    bottom = box.bottom - _px(props.get("bIns", 45720))
    height = 1.5 * em
    if em <= 0 or height > bottom - top:
        return
    anchor = props.get("anchor", "t")
    if anchor == "ctr":
        top = (top + bottom - height) / 2
    elif anchor == "b":
        top = bottom - height
    elif anchor != "t":
        return
    for words in (text, text.split()[0]):
        advances = estimate_text_cluster_widths(
            words, em, "700" if run.get("b") in ("1", "true") else "400", font_family=family
        )
        # Leave room for font substitution and side bearings.
        width = sum(advances) * 1.15
        if width > right - left:
            return
        start = {"l": left, "ctr": (left + right - width) / 2, "r": right - width}[align]
        yield _Box(start, top, start + width, top + height), words.strip()
        if align != "l" or text != text.strip() or words == text.split()[0]:
            return


def _single_line(element: Any, box: _Box) -> _Box | None:
    # Placement transforms grouped frames into slide coordinates, but their font
    # sizes and insets stay in the group's coordinates.
    if (
        element.getparent().tag != f"{_P}spTree"
        or element.find(f".//{_P}ph") is not None
        or element.find(f"{_P}nvSpPr/{_P}cNvSpPr[@txBox='1']") is None
    ):
        return None
    # Only the full, unwrapped line can rule out a collision. A first word sufficient
    # for a contrast check says nothing about where the rest of the text lies.
    body = element.find(f"{_P}txBody")
    if body is None:
        return None
    props = body.find(f"{_A}bodyPr")
    para = body.find(f"{_A}p/{_A}pPr")
    if (
        props is None
        or props.get("wrap") != "none"
        or props.get("numCol", "1") != "1"
        or props.get("anchor", "t") != "t"
        or props.get("compatLnSpc", "0") != "0"
        or props.get("spcFirstLastPara", "0") != "0"
        or props.find(f"{_A}prstTxWarp") is not None
        or body.find(f"{_A}lstStyle/*") is not None
        or para is None
        or not para.get("algn")
        or len(para)
        or props.find(f"{_A}normAutofit") is not None
        or body.find(f".//{_A}fld") is not None
        or body.find(f".//{_A}rPr[@baseline]") is not None
    ):
        return None
    return next((area for area, _ in _footprints(element, box)), None)


def _box(element: Any) -> _Box | None:
    xfrm = element.find(f".//{_A}xfrm")
    off = xfrm.find(f"{_A}off") if xfrm is not None else None
    ext = xfrm.find(f"{_A}ext") if xfrm is not None else None
    if off is None or ext is None:
        return None
    left, top = _px(off.get("x")), _px(off.get("y"))
    return _Box(left, top, left + _px(ext.get("cx")), top + _px(ext.get("cy")))


def _ink(element: Any, box: _Box) -> _Box:
    sizes = [int(r.get("sz")) for r in element.iter(f"{_A}rPr") if r.get("sz")]
    em = max(sizes) / 100 * _px_per_pt() if sizes else 0.0
    top, bottom = box.top + _INK_TOP_EM * em, box.bottom - _INK_BOTTOM_EM * em
    width = (box.right - box.left) * _INK_WIDTH
    p_pr = element.find(f".//{_A}pPr")
    align = p_pr.get("algn", "l") if p_pr is not None else "l"
    if align == "r":
        return _Box(box.right - width, top, box.right, bottom)
    if align == "ctr":
        middle = (box.left + box.right) / 2
        return _Box(middle - width / 2, top, middle + width / 2, bottom)
    return _Box(box.left, top, box.left + width, bottom)


def _px(emu: Any) -> float:
    return int(emu) / _UNIT.get()


def _px_per_pt() -> float:
    return _EMU_PER_PT / _UNIT.get()


def _quote(text: str) -> str:
    return f'"{text[:40]}…"' if len(text) > 40 else f'"{text}"'


# None of these names a smaller size as the way out: in the user's deck the size is theirs, and
# a model that is offered it takes it.
def _outside(texts: list[_Text], width: float, height: float) -> Iterator[str]:
    for t in texts:
        sides = [
            name
            for name, past in (
                ("left", -t.ink.left),
                ("top", -t.ink.top),
                ("right", t.ink.right - width),
                ("bottom", t.ink.bottom - height),
            )
            if past > _TOLERANCE_PX
        ]
        if sides:
            yield (
                f"text {_quote(t.text)} runs past the {' and '.join(sides)} edge of the page "
                f"(x {t.ink.left:.0f} to {t.ink.right:.0f}, y {t.ink.top:.0f} to "
                f"{t.ink.bottom:.0f} on a {width:.0f} x {height:.0f} page): move it, break it into "
                "more lines or shorten it"
            )


def _overlaps(texts: list[_Text], measured_lines: bool) -> Iterator[str]:
    # Faint text over other text is decoration (a large page number set behind a card) or is
    # already reported as hard to read.
    legible = [t for t in texts if t.contrast is None or t.contrast >= _MIN_CONTRAST]
    for i, a in enumerate(legible):
        for b in legible[i + 1 :]:
            wide = min(a.ink.right, b.ink.right) - max(a.ink.left, b.ink.left)
            high = min(a.ink.bottom, b.ink.bottom) - max(a.ink.top, b.ink.top)
            smaller = min(a.ink.bottom - a.ink.top, b.ink.bottom - b.ink.top)
            if wide > _TOLERANCE_PX and high > _OVERLAP_SHARE * smaller:
                if not measured_lines:
                    # Font substitution and capitalization can change the advance.
                    # Only use vertical separation to dismiss a frame intersection.
                    if (
                        a.line
                        and b.line
                        and (a.line.bottom < b.line.top or b.line.bottom < a.line.top)
                    ):
                        continue
                    yield (
                        f"text {_quote(a.text)} and text {_quote(b.text)} may overlap: "
                        "check the rendered slide before moving either text"
                    )
                    continue
                yield (
                    f"text {_quote(a.text)} and text {_quote(b.text)} are drawn over each "
                    f"other (around x {max(a.ink.left, b.ink.left):.0f}, "
                    f"y {max(a.ink.top, b.ink.top):.0f}): move one or shorten it"
                )


def _grown_tables(slide: Any, texts: list[_Text], height: float) -> Iterator[str]:
    """A table's rows grow when a cell's text wraps, so its bottom is lower than its frame says;
    reported only where the grown table runs into text or off the page."""
    for frame in slide.iter(f"{_P}graphicFrame"):
        table = frame.find(f".//{_A}tbl")
        xfrm = frame.find(f"{_P}xfrm")
        if table is None or xfrm is None:
            continue
        off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
        left, top = _px(off.get("x")), _px(off.get("y"))
        right = left + _px(ext.get("cx"))
        stated = top + _px(ext.get("cy"))
        bottom = top + _table_height(table)
        if bottom <= stated + _TOLERANCE_PX:
            continue
        hit = [
            t
            for t in texts
            if min(t.ink.right, right) - max(t.ink.left, left) > _TOLERANCE_PX
            and min(t.ink.bottom, bottom) - max(t.ink.top, stated) > _TOLERANCE_PX
        ]
        if not hit and bottom <= height:
            continue
        name = frame.find(f".//{_P}cNvPr").get("name", "")
        over = f"over text {_quote(hit[0].text)}" if hit else "past the bottom of the page"
        yield (
            f"table {name!r}: cells whose text wraps make its rows taller, so it reaches y "
            f"{bottom:.0f} instead of {stated:.0f}, {over}: widen the narrow columns, shorten "
            "the long cells or use fewer rows"
        )


def _spilled(slide: Any, prs: Any) -> Iterator[str]:
    for spill in spills(slide, prs.slide_width or 0, prs.slide_height or 0):
        box = "its own box" if spill.own_shape else "the card or picture it is set on"
        yield (
            f"text {_quote(spill.text)} runs about {spill.lines:.1f} lines past the "
            f"{' and '.join(spill.sides)} edge of {box}: make the box larger, move it up or "
            "shorten it"
        )


def _table_height(table: Any) -> float:
    widths = [_px(c.get("w")) for c in table.iter(f"{_A}gridCol")]
    total = 0.0
    for row in table.iter(f"{_A}tr"):
        height = _px(row.get("h", 0))
        for width, cell in zip(widths, row.findall(f"{_A}tc"), strict=False):
            if cell.get("hMerge") or cell.get("vMerge") or cell.get("gridSpan"):
                continue
            sizes = [int(r.get("sz")) for r in cell.iter(f"{_A}rPr") if r.get("sz")]
            size = (max(sizes) / 100 if sizes else 18) * _px_per_pt()
            inner = max(width - 2 * _CELL_MARGIN_X * _px_per_pt(), 1.0)
            lines = sum(
                max(1, math.ceil(estimate_text_width(_cell_text(p), size) / inner))
                for p in cell.iter(f"{_A}p")
            )
            height = max(height, lines * size * _CELL_LINE + 2 * _CELL_MARGIN_Y * _px_per_pt())
        total += height
    return total


def _cell_text(paragraph: Any) -> str:
    return "".join(t.text or "" for t in paragraph.iter(f"{_A}t"))


def _contrast(texts: list[_Text]) -> tuple[list[str], list[str]]:
    unreadable: list[str] = []
    faint: list[tuple[float, str]] = []
    for t in texts:
        if t.contrast is None or t.contrast >= _MIN_CONTRAST:
            continue
        described = (
            f"{_quote(t.checked_text or t.text)} #{t.colour} on #{t.behind} ({t.contrast:.1f}:1)"
        )
        if t.contrast < _UNREADABLE:
            # A watermark digit or two is drawn this faint on purpose.
            if len(t.text) > _WATERMARK_CHARS:
                unreadable.append(
                    f"text {described} cannot be read: change its colour or what is behind it"
                )
        else:
            faint.append((t.contrast, described))
    warnings = [
        f"contrast unverified for {_quote(t.text)}: inspect the background behind the text"
        for t in texts
        if t.unverified
    ]
    if faint:
        faint.sort()
        more = f" and {len(faint) - _LISTED} more" if len(faint) > _LISTED else ""
        warnings.append(
            f"text hard to read, contrast below {_MIN_CONTRAST:g}:1: "
            + "; ".join(text for _ratio, text in faint[:_LISTED])
            + f"{more}. Darken the text or lighten what is behind it, unless it is decoration "
            "meant to be faint"
        )
    return unreadable, warnings


def _background(slide: Any) -> str | None:
    layout = slide.slide_layout
    master = layout.slide_master
    for layer in (slide, layout, master):
        bg = layer.element.find(f"{_P}cSld/{_P}bg")
        if bg is not None:
            break
    else:
        return None
    colour = bg.find(f"{_P}bgPr/{_A}solidFill/{_A}srgbClr")
    if colour is not None and not len(colour):
        return str(colour.get("val")).upper()
    # The standard blank layout inherits the master's first background style.
    ref = bg.find(f"{_P}bgRef[@idx='1001']/{_A}schemeClr")
    if ref is None or len(ref) or ref.get("val") != "bg1":
        return None
    mapping = master.element.find(f"{_P}clrMap")
    for layer in (layout, slide):
        override = layer.element.find(f"{_P}clrMapOvr/{_A}overrideClrMapping")
        if override is not None:
            mapping = override
    if mapping is None or mapping.get("bg1") != "lt1":
        return None
    try:
        theme = parse_xml(master.part.part_related_by(RT.THEME).blob)
    except (KeyError, ValueError):
        return None
    styles = theme.find(f".//{_A}bgFillStyleLst")
    if styles is None or not len(styles) or styles[0].tag != f"{_A}solidFill":
        return None
    placeholder = styles[0].find(f"{_A}schemeClr")
    if placeholder is None or len(placeholder) or placeholder.get("val") != "phClr":
        return None
    light = theme.find(f".//{_A}clrScheme/{_A}lt1")
    if light is None or len(light) != 1 or len(light[0]):
        return None
    if light[0].tag == f"{_A}srgbClr":
        return str(light[0].get("val")).upper()
    return light[0].get("lastClr") if light[0].tag == f"{_A}sysClr" else None


def _rectangular(element: Any, geom: Any, area: _Box) -> bool:
    if geom is None or geom.get("prst") == "rect":
        return True
    box = _box(element)
    if geom.get("prst") != "roundRect" or box is None:
        return False
    # The central horizontal and vertical strips exclude all four rounded corners.
    adj = geom.find(f"{_A}avLst/{_A}gd[@name='adj']")
    formula = adj.get("fmla", "") if adj is not None else "val 16667"
    if not re.fullmatch(r"val [0-9]+", formula):
        return False
    radius = min(box.right - box.left, box.bottom - box.top) * int(formula[4:]) / 100000
    return (box.left + radius <= area.left and area.right <= box.right - radius) or (
        box.top + radius <= area.top and area.bottom <= box.bottom - radius
    )


def _paint_over(below: str | None, element: Any, area: _Box) -> str | None:
    """Only uniform rectangular paint can establish a known colour across the area."""
    if element.tag == f"{_P}pic":
        return None
    props = element.find(f"{_P}spPr")
    if props is None or props.find(f"{_A}noFill") is not None:
        return below
    solid = props.find(f"{_A}solidFill/{_A}srgbClr")
    if solid is None:
        if (
            any(child.tag.endswith("Fill") for child in props)
            or element.find(f"{_P}style/{_A}fillRef") is not None
        ):
            return None
        return below
    geom = props.find(f"{_A}prstGeom")
    xfrm = props.find(f"{_A}xfrm")
    if (
        not _rectangular(element, geom, area)
        or props.find(f"{_A}custGeom") is not None
        or (xfrm is not None and xfrm.get("rot", "0") != "0")
        or any(c.tag not in (f"{_A}alpha", f"{_A}alphaMod") for c in solid)
    ):
        return None
    if _alpha(solid) == 0:
        return below
    if _alpha(solid) < 1 and below is None:
        return None
    return _effective(solid, below)


def _run_colours(element: Any) -> Iterator[Any]:
    yield from element.iterfind(f".//{_A}rPr/{_A}solidFill/{_A}srgbClr")


def _effective(colour: Any, behind: str | None) -> str:
    """A translucent text colour as it shows over what is behind it."""
    value, alpha = str(colour.get("val")).upper(), _alpha(colour)
    return value if alpha >= 1 or behind is None else _blend(value, alpha, behind)


def _alpha(colour: Any) -> float:
    """The emitter writes a fill's opacity as `alpha` and a text run's as `alphaMod`."""
    alpha = 1.0
    for tag in ("alpha", "alphaMod"):
        found = colour.find(f"{_A}{tag}")
        if found is not None:
            alpha *= int(found.get("val")) / 100000
    return alpha


def _blend(top: str, alpha: float, below: str) -> str:
    return "".join(
        f"{round(t * alpha + b * (1 - alpha)):02X}"
        for t, b in zip(_rgb(top), _rgb(below), strict=True)
    )


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    return int(hex_colour[0:2], 16), int(hex_colour[2:4], 16), int(hex_colour[4:6], 16)


def _luminance(hex_colour: str) -> float:
    def linear(channel: int) -> float:
        c = channel / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in _rgb(hex_colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(a: str, b: str) -> float:
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _data(slide: Any) -> list[_Text]:
    """What a native chart or table on the slide shows: its cells, categories and values.
    A chart's data lives in its own part, outside the slide's XML."""
    found: list[str] = []
    for frame in slide._element.iter(f"{_P}graphicFrame"):
        found.extend(t.text or "" for t in frame.iter(f"{_A}t"))
    for shape in walk(slide.shapes):
        if not getattr(shape, "has_chart", False):
            continue
        try:
            chart = read_chart(shape)
        except (AttributeError, KeyError, ValueError):
            # The figures' own check has named this chart as one that can't be read.
            continue
        found += [chart.title, *chart.axes]
        # Each value on a line of its own: a label beside it would hide its sign.
        found += [part for one in chart.series for point in one.points or () for part in point]
    return [_Text(text, _Box(0, 0, 0, 0), None, "", None) for text in found if text.strip()]


def number_values(text: str) -> list[tuple[str, Decimal]]:
    """Every number in `text` as written, with its value in ones: 261.5 万 is 2615000."""
    return [(number, value) for number, value, _sign in _signed_values(text)]


def _signed_values(text: str) -> list[tuple[str, Decimal, int]]:
    """`number_values`, each with its sign: -1, 1, or 0 where the text leaves it open, as a
    hyphen does in a range, a date or a name and brackets do in accounts."""
    folded = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", unicodedata.normalize("NFKC", text))
    found = []
    for match in _VALUE.finditer(folded):
        number, word, letter = match.groups(default="")
        scale = _MAGNITUDES.get(word.lower()) or _LETTERS.get(letter.lower(), 1)
        before = folded[max(0, match.start() - 12) : match.start()]
        found.append((number, Decimal(number) * scale, _sign(before)))
    return found


def _sign(before: str) -> int:
    # Without the line's start, a sign that comes first would pass for the character before it.
    match = _BEFORE_NUMBER.search("\n" + before)
    previous, gap, mark = match.groups() if match else ("", "", "")
    if mark in ("", "+"):
        return 1
    if mark in "(±~":
        return 0
    if (previous.isdigit() or (previous and previous in _RANGE_FOLLOWS)) and "\n" not in gap:
        return 0
    # Joined to a Latin word it is a hyphen (COVID-19); Chinese text sets no space there.
    joined = previous and not gap and previous not in _SIGN_FOLLOWS and previous < "\u3400"
    return 0 if joined else -1


def _signs(text: str) -> dict[Decimal, set[int]]:
    signs: dict[Decimal, set[int]] = {}
    for _number, value, sign in _signed_values(text):
        signs.setdefault(value, set()).add(sign)
    return signs


def _other_signs(texts: list[_Text], signs: dict[Decimal, set[int]]) -> Iterator[str]:
    shown = _signed_values(_UNIT_LABEL.sub(" ", "\n".join(t.text for t in texts)))
    found = {
        ("-" if sign < 0 else "") + number
        for number, value, sign in shown
        if sign and value and is_claim(number) and signs.get(value) == {-sign}
    }
    if found:
        yield (
            f"numbers the source files have only with the other sign: {', '.join(sorted(found))}. "
            "Fine where the words say the direction (fell by 5 for -5); otherwise correct the sign"
        )


def known_numbers(text: str) -> set[str | Decimal]:
    """The numbers of a source, both as written and by value, for `is_known`."""
    return {item for pair in number_values(text) for item in pair}


def is_claim(number: str) -> bool:
    """Whether a number says something about the world; a page number or a day does not."""
    return "." in number or int(number) > _SMALL_INTEGER


def claims(text: str) -> list[tuple[str, Decimal]]:
    """The numbers of `text` that are claims, each with its value, leaving out a unit spelled
    out in brackets: "(10,000 units)" under a 万辆 axis says what the axis counts."""
    return [(n, v) for n, v in number_values(_UNIT_LABEL.sub(" ", text)) if is_claim(n)]


def is_known(number: str, value: Decimal, known: set[str | Decimal]) -> bool:
    return number in known or value in known


def _unknown_numbers(texts: list[_Text], known: set[str | Decimal]) -> Iterator[str]:
    values = claims("\n".join(t.text for t in texts))
    found = sorted(
        {n for n, v in values if not is_known(n, v, known)},
        key=float,
    )
    if found:
        yield (
            f"numbers no source file has: {', '.join(found)}. Axis ticks and figures computed "
            "from the sources are fine; a number that is neither must come out"
        )
