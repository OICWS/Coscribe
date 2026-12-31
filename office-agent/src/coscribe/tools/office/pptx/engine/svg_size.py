"""Size a text run in SVG, preserving its top and horizontal alignment."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx import convert_page, svg_box, svg_lines
from coscribe_pptx.compiler import PageReport
from coscribe_pptx.svg_to_section import _HEIGHT_ROOM
from coscribe_pptx.text_box import TextBox
from coscribe_pptx.verification import VerificationError
from lxml import etree

from .object_ids import bind_ids
from .svg_objects import Box, Change, Changed, _box, _place, _style
from .svg_text import canonical, find_owners, parse

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


@dataclass(frozen=True)
class Sized(Change):
    size: float = 0
    line_step: float | None = None
    spacing: int | None = None


def _requested(first: etree._Element, last: etree._Element) -> tuple[int, Box, float] | None:
    if len(first) != len(last):
        return None
    pairs = [(a, b) for a, b in zip(first, last, strict=True) if canonical(a) != canonical(b)]
    if len(pairs) != 1:
        return None
    old, new = pairs[0]
    if old.tag != "p" or new.tag != "p":
        return None
    before, after = _style(old), _style(new)
    saved, asked = before.pop("font-size", ""), after.pop("font-size", "")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?px", asked) or saved == asked or before != after:
        return None
    box = _box(before)
    new.set("style", old.get("style", ""))
    if not box or canonical(first) != canonical(last):
        return None
    size = float(asked[:-2])
    return (first.index(old), box, size) if size > 0 and math.isfinite(size) else None


def _planned(leaf: etree._Element) -> TextBox:
    return svg_box.plan_box(ET.fromstring(etree.tostring(leaf, with_tail=False)), PageReport("box"))


def _native(box: Box) -> Box:
    # The panel adds room to the native text frame. Verify the real height
    # separately from the canvas height that includes the extra room.
    return (*box[:3], box[3] / _HEIGHT_ROOM)


def project(
    page: Path, slide: str, original: str, submitted: str, root: Path, scale: float
) -> Changed | None:
    before = parse(original)
    bind_ids(before, slide)
    request = _requested(before, parse(submitted))
    if request is None:
        return None
    index, initial, size = request
    old = before[index]
    key = old.attrib["id"]
    svg = parse(page.read_text(encoding="utf-8"))
    owners = find_owners(svg, page, slide, root, before, tags=("text",))
    if owners is None or key not in owners:
        return None
    leaf = owners[key]
    if leaf.get("id") is None:
        if any(n.get("id") == key for n in svg.iter()):
            return None
        leaf.set("id", key)
    labelled = etree.tostring(svg, encoding="unicode")
    line_step = svg_lines.advance(leaf, _style(old).get("line-height", ""), size, scale)
    wrapping = svg_box.EXTENT in leaf.attrib
    frame = _planned(leaf).box if wrapping else _native(initial)
    leaf.set("font-size", f"{size / scale:.12g}")
    # SVG uses the baseline, the card uses the top of the frame. Measure
    # once to move that baseline and again to check the actual final page.
    for trial in (True, False):
        updated = etree.tostring(svg, encoding="unicode")
        try:
            rendered, _ = convert_page(updated, svg_dir=page.parent, resource_root=root)
        except (ValueError, SyntaxError):
            return None
        actual = parse(rendered)
        bind_ids(actual, slide)
        if len(actual) != len(before):
            return None
        shown = actual[index]
        props = _style(shown)
        box = _box(props)
        if box is None:
            return None
        anchor = {"right": 1.0, "center": 0.5}.get(props.get("text-align", ""), 0.0)
        expected = initial[0] + (initial[2] - box[2]) * anchor
        # The emitter's side bearing varies with the size as well.
        if trial and (box[0] != expected or box[1] != initial[1]):
            try:
                _place(leaf, Change(key, box, (expected, initial[1], box[2], box[3])), scale)
            except (ValueError, KeyError):
                return None
            continue
        style = _style(old)
        _box(style)
        style["font-size"] = f"{size:g}px"
        if props != style or abs(box[1] - initial[1]) > 0.02 or abs(box[0] - expected) > 0.02:
            return None
        shown.set("style", old.get("style", ""))
        if canonical(actual) != canonical(before):
            return None
        if wrapping:
            planned = _planned(leaf)
            if len(planned.paragraphs) != 1 or not planned.line_height:
                return None
            spacing = round(planned.paragraphs[0].size * planned.line_height * 50)
            change = Sized(key, frame, planned.box, is_text=True, size=size, spacing=spacing)
        else:
            change = Sized(key, frame, _native(box), is_text=True, size=size, line_step=line_step)
        return Changed(updated, labelled, (change,), scale)
    return None


def apply(shape: Any, change: Sized, px: float) -> None:
    # Every other part of the run and its drawing is left in place for
    # the byte comparison with the independently built slide.
    runs = shape.findall(f"{_P}txBody/{_A}p/{_A}r/{_A}rPr")
    hundredths = change.size * px / 127
    if not runs or abs(hundredths - round(hundredths)) > 1e-6:
        raise VerificationError("PowerPoint save refused, imprecise text size.")
    if change.line_step is not None:
        paragraphs = shape.findall(f"{_P}txBody/{_A}p")
        for paragraph in paragraphs:
            step = paragraph.find(f"{_A}pPr/{_A}lnSpc/{_A}spcPts")
            if step is None or len(paragraphs) < 2:
                raise VerificationError("PowerPoint save refused, missing paragraph spacing.")
            step.set("val", str(round(change.line_step * px / 127)))
    if change.spacing is not None:
        paragraph = shape.find(f"{_P}txBody/{_A}p")
        spacing = paragraph.find(f"{_A}pPr/{_A}lnSpc/{_A}spcPts")
        end = paragraph.find(_A + "endParaRPr")
        if spacing is None or end is None:
            raise VerificationError("PowerPoint save refused, incomplete text box.")
        spacing.set("val", str(change.spacing))
        runs.append(end)
    for style in runs:
        style.set("sz", str(round(hundredths)))
