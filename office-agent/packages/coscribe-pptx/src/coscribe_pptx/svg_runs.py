"""Keep the SVG line structure and the exact characters underneath a style selection."""

from __future__ import annotations

from typing import NamedTuple

from lxml import etree

from . import svg_lines
from .svg_lines import SVG
from .text_layout import Run

_PAINT = {"fill", "font-weight", "font-style", "text-decoration"}


class Ink(NamedTuple):
    bold: bool
    italic: bool
    underline: bool
    colour: str


# A line break in the editor has no paint of its own in DrawingML.
BREAK = ("\n", Ink(False, False, False, ""))


def letters(runs: list[Run]) -> tuple[tuple[str, Ink], ...]:
    result: list[tuple[str, Ink]] = []
    for run in runs:
        if run.text == "\n":
            result.append(BREAK)
            continue
        ink = Ink(run.font.bold, run.font.italic, run.underline, run.colour)
        result.extend((c, ink) for c in run.text.replace("\u00a0", " "))
    return tuple(result)


def write(leaf: etree._Element, runs: list[Run]) -> bool:
    # Do not flatten positioned lines, named spans, script-specific fonts or
    # a decoration the selection cannot represent.
    if leaf.tag != SVG + "text" or "line-through" in leaf.get("text-decoration", ""):
        return False
    if svg_lines.paragraphs(leaf):
        if all(not len(line) for line in leaf):
            leaf.set("data-shared-script", "1")
        lines: list[list[Run]] = [[]]
        for run in runs:
            if run.text == "\n":
                lines.append([])
            else:
                lines[-1].append(run)
        return len(lines) == len(leaf) and all(
            _paint(span, line) for span, line in zip(leaf, lines, strict=True)
        )
    return _paint(leaf, runs)


def _paint(leaf: etree._Element, runs: list[Run]) -> bool:
    for child in leaf:
        if (
            child.tag != SVG + "tspan"
            or len(child)
            or set(child.attrib) - _PAINT
            or "line-through" in child.get("text-decoration", "")
        ):
            return False
    original = "".join(leaf.itertext())
    if not original or original.replace("\u00a0", " ") != "".join(c for c, _ in letters(runs)):
        return False
    if not len(leaf) and leaf.tag == SVG + "text":
        leaf.set("data-shared-script", "1")
    leaf.text = None
    for child in list(leaf):
        leaf.remove(child)
    offset = 0
    for run in runs:
        span = etree.SubElement(leaf, SVG + "tspan")
        span.set("font-weight", "bold" if run.font.bold else "normal")
        span.set("font-style", "italic" if run.font.italic else "normal")
        span.set("text-decoration", "underline" if run.underline else "none")
        span.set("fill", "#" + run.colour)
        span.text = original[offset : offset + len(run.text)]
        offset += len(run.text)
    return True
