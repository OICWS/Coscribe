"""Where a section's text breaks into lines, and so how tall its box must be.

A section gives each text box its width and height; PowerPoint and the browser then wrap the text
inside that width. Neither can be asked here, so lines are broken the way both do it (at spaces,
between CJK characters, never before closing punctuation), with the per-character advances of the
faces PowerPoint draws in, and a box whose lines need more height than it has is reported.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from ._native_svg.svg_to_pptx.drawingml.utils import (
    detect_text_lang,
    estimate_text_cluster_widths,
    is_cjk_char,
    split_project_text_clusters,
    text_has_rtl_characters,
    text_uses_rtl,
)

# Our advances are PowerPoint's within a few percent, not exactly: breaking a little short of the
# width keeps a line that just fits here from wrapping once more there and overflowing the box.
_WIDTH_MARGIN = 0.97
# Line-break rules (kinsoku) shared by Chinese and Japanese: these never start or end a line.
_NO_LINE_START = set("，。、；：？！）」』》〉】〕’”…—%‰,.;:?!)]}")
_NO_LINE_END = set("（「『《〈【〔‘“([{")
# Spaces and joiners that tie what stands on both sides of them to one line.
_NO_BREAK = set("\u00a0\u2007\u202f\u2060\ufeff")


# PowerPoint's single line spacing is the face's own height: 1.32 em for Microsoft YaHei, the
# tallest of the default faces, so a box measured with it holds the text in any of them.
NORMAL_LINE_HEIGHT = 1.32


@dataclass(frozen=True)
class Font:
    family: str
    size: float  # px on the 1920-wide canvas
    bold: bool = False
    italic: bool = False
    tracking: float = 0.0  # px added after each character (letter-spacing)


@dataclass(frozen=True)
class Run:
    text: str  # "\n" is a line break inside the paragraph
    font: Font
    colour: str = "000000"
    underline: bool = False


@dataclass
class Paragraph:
    runs: list[Run]
    size: float  # the paragraph's own font size, which sets its line spacing
    indent: float = 0.0  # px taken by a bullet or number
    space_before: float = 0.0


@dataclass(frozen=True)
class _Unit:
    """Text that stays on one line: a word, one CJK character with the punctuation tied to it."""

    width: float
    trailing_space: float  # a space after the unit, dropped when the line ends there
    newline: bool = False
    # The unit's own characters and its trailing space, for drawing the lines.
    pieces: tuple[tuple[str, float, Run], ...] = ()
    space: tuple[tuple[str, float, Run], ...] = ()


Line = list[tuple[str, Run]]


def line_count(paragraph: Paragraph, width: float, margin: float = _WIDTH_MARGIN) -> int:
    """`margin` 1 is the likeliest count, for a text that is described and not laid out."""
    available = (width - paragraph.indent) * margin
    lines, used = 1, 0.0
    for unit in _units(paragraph.runs):
        if unit.newline:
            lines, used = lines + 1, 0.0
            continue
        if used and used + unit.width > available:
            lines, used = lines + 1, 0.0
        while unit.width > available and used == 0.0:
            # A word wider than the line: PowerPoint breaks it between letters.
            lines += 1
            unit = _Unit(unit.width - available, unit.trailing_space)
        used += unit.width + unit.trailing_space
    return lines


def natural_width(paragraph: Paragraph) -> float:
    """The width of the paragraph's longest line when only its own breaks end one."""
    widths = [0.0]
    for run in paragraph.runs:
        for cluster, advance in _clusters(run):
            if cluster == "\n":
                widths.append(0.0)
            else:
                widths[-1] += advance
    return paragraph.indent + max(widths)


def lines(paragraph: Paragraph, width: float) -> list[Line]:
    """The paragraph broken into lines as `line_count` counts them, each line its text by run,
    for drawing the slide when PowerPoint is not there to draw it."""
    available = (width - paragraph.indent) * _WIDTH_MARGIN
    found: list[list[tuple[str, float, Run]]] = [[]]
    used = 0.0
    for unit in _units(paragraph.runs):
        if unit.newline:
            found.append([])
            used = 0.0
            continue
        if used and used + unit.width > available:
            found.append([])
            used = 0.0
        for piece in unit.pieces:
            if used and used + piece[1] > available:
                found.append([])  # a word wider than the line breaks between letters
                used = 0.0
            found[-1].append(piece)
            used += piece[1]
        found[-1].extend(unit.space)
        used += unit.trailing_space
    return [_merged(line) for line in found]


def _merged(line: list[tuple[str, float, Run]]) -> Line:
    while line and _is_space(line[-1][0]):
        line.pop()
    merged: Line = []
    for text, _advance, run in line:
        if merged and merged[-1][1] is run:
            merged[-1] = (merged[-1][0] + text, run)
        else:
            merged.append((text, run))
    return merged


def text_height(paragraphs: Sequence[Paragraph], width: float, line_height: float | None) -> float:
    """Px the paragraphs take at `width`, with exact line spacing `line_height` times each
    paragraph's size, as the compiled text box sets it; None is the font's own single spacing."""
    line_height = NORMAL_LINE_HEIGHT if line_height is None else line_height
    total = 0.0
    for i, paragraph in enumerate(paragraphs):
        if i:
            total += paragraph.space_before
        total += line_count(paragraph, width) * paragraph.size * line_height
    return total


def _units(runs: Sequence[Run]) -> Iterator[_Unit]:
    width, space, last = 0.0, 0.0, ""
    pieces: list[tuple[str, float, Run]] = []
    spaces: list[tuple[str, float, Run]] = []
    for run in runs:
        for cluster, advance in _clusters(run):
            if cluster == "\n":
                if width or space:
                    yield _Unit(width, 0.0, pieces=tuple(pieces))
                yield _Unit(0.0, 0.0, newline=True)
                width, space, last = 0.0, 0.0, ""
                pieces, spaces = [], []
                continue
            if _is_space(cluster):
                space += advance
                spaces.append((cluster, advance, run))
                continue
            if (width or space) and _breaks_between(last, cluster, bool(space)):
                yield _Unit(width, space, pieces=tuple(pieces), space=tuple(spaces))
                width, space = 0.0, 0.0
                pieces, spaces = [], []
            width += space + advance
            pieces.extend(spaces)
            pieces.append((cluster, advance, run))
            space, last, spaces = 0.0, cluster, []
    if width or space:
        yield _Unit(width, space, pieces=tuple(pieces), space=tuple(spaces))


def _clusters(run: Run) -> Iterator[tuple[str, float]]:
    font = run.font
    for i, part in enumerate(run.text.split("\n")):
        if i:
            yield ("\n", 0.0)
        if part:
            clusters = split_project_text_clusters(part)
            widths = estimate_text_cluster_widths(
                part,
                font.size,
                "700" if font.bold else "400",
                font_family=font.family,
                font_style="italic" if font.italic else "normal",
            )
            yield from ((c, w + font.tracking) for c, w in zip(clusters, widths, strict=True))


def _is_space(cluster: str) -> bool:
    """A space a line can end at."""
    return cluster.isspace() and _NO_BREAK.isdisjoint(cluster)


def _breaks_between(before: str, after: str, spaced: bool) -> bool:
    if after[0] in _NO_LINE_START or (before and before[-1] in _NO_LINE_END):
        return False
    if spaced:
        return True
    if after[0] in _NO_BREAK or (before and before[-1] in _NO_BREAK):
        return False
    return _is_cjk(before) or _is_cjk(after)


def _is_cjk(cluster: str) -> bool:
    return any(is_cjk_char(ch) for ch in cluster)


def line_profile(text: str) -> tuple[str, bool, bool, set[bool]]:
    """The converter's inputs, besides the glyphs, that place a line's first baseline."""
    # Even a space can bring a second font into the ascent calculation without
    # changing the language.
    slots = {is_cjk_char(char) for char in text}
    return detect_text_lang(text), text_uses_rtl(text), text_has_rtl_characters(text), slots
