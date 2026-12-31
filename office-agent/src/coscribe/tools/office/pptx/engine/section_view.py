"""A slide section drawn as one SVG, for the Slides panel's thumbnails, Present and downloads.

Shapes, pictures and drawings are the SVG the compiler hands to the emitter; text is laid out in
lines as the checks measure it (`text_layout.lines`), since an image has no text flow of its own.
Lines can differ from PowerPoint's by a word where the estimated advances are off; the editor
draws the slide being edited with the browser's own text instead. The first line sits where
PowerPoint puts it, by the emitter's own rule, and a converted SVG page's text starts where the page
started it, so its text stays where the page drew it and the editor can line its own text up with
this drawing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx import svg_box
from coscribe_pptx.compiler import SVG_NS, PageReport
from coscribe_pptx.rendering import (
    drawingml_text_baseline_offset,
    parse_font_family,
    text_frame_room,
)
from coscribe_pptx.section_format import (
    CANVAS,
    TEMPLATE_SIZES,
    SectionError,
    parse_section,
    section_canvas,
)
from coscribe_pptx.sections import plan_element
from coscribe_pptx.text_box import TextBox
from coscribe_pptx.text_layout import NORMAL_LINE_HEIGHT, Paragraph, Run, lines, text_height

_S = f"{{{SVG_NS}}}"
# Where the baseline sits in a line after the first, as a share of the font size below the line's
# middle: about where the default faces put it.
_BASELINE = 0.36
# The emitter's rule measures in px of a 1280-wide page; the canvas is 1920 wide.
_PAGE_PX = CANVAS[0] / 1280
_ANCHOR = {"l": "start", "just": "start", "ctr": "middle", "r": "end"}
_ROOM_SIDE = {"l": 1.0, "r": -1.0}
_SHIFT = {"t": 0.0, "ctr": 0.5, "b": 1.0}


@dataclass
class Part:
    kind: str  # "text", "drawing", or "refused" for one the compiler would refuse
    drawn: list[ET.Element]
    # Text only: how far right of its box the drawing starts it, canvas px.
    nudge: float = 0.0


def section_drawing(
    text: str,
    parts: list[Part] | None = None,
    *,
    page_size: str | None = None,
    template: bool = False,
) -> ET.Element:
    """The section `text` as an SVG element on its deck canvas, in the section's order.
    Charts and tables are left as their native markers and icons as `<use>`, for the caller to
    draw from the built slide; an element the compiler would refuse is left out. Raises
    `SectionError` for a section that cannot be read at all.

    `parts`, when given, gets one entry per element of the section (its `<aside>` aside): what
    kind it is and the drawing's elements that draw it, for the editor to place one by one."""
    section = parse_section(text)
    size = section.page_size or TEMPLATE_SIZES.get(page_size or "")
    width, height = section_canvas(size) if size else CANVAS
    root = ET.Element(
        f"{_S}svg",
        {
            "viewBox": f"0 0 {width} {height}",
            "width": str(width),
            "height": str(height),
            "font-family": section.font,
        },
    )
    # The template underlay already paints the built slide background below the artwork.
    if not template:
        ET.SubElement(
            root,
            f"{_S}rect",
            {"width": "100%", "height": "100%", "fill": f"#{section.background or 'FFFFFF'}"},
        )
    report = PageReport("view")
    for elem, style in section.elements:
        before = len(root)
        try:
            kind, item = plan_element(elem, style, section, root, report)
        except SectionError:
            kind = "refused"
        if kind == "text":
            root.append(_text_group(item))
        elif kind == "drawing" and item[1] != 1.0:
            svg, scale = item
            svg.set("transform", f"scale({scale:g}) {svg.get('transform', '')}".strip())
        if kind == "drawing":
            # A rounded picture with a shadow is an image inside the group that carries it.
            svg = item[0]
            carried = svg.tag == f"{_S}g" and svg.get("filter") and len(svg) == 1
            image = svg[0] if carried else svg
            if image.tag == f"{_S}image" and image.get("stroke"):
                root.append(_outline(image, root))
        if parts is not None:
            nudge = _page_nudge(item) if kind == "text" else 0.0
            parts.append(Part(kind, list(root)[before:], nudge))
    return root


def _outline(image: ET.Element, root: ET.Element) -> ET.Element:
    """A picture's border, drawn over it (the browser does not stroke an `<image>`), with the
    corners of the clip that rounds the picture."""
    box = {k: image.attrib[k] for k in ("x", "y", "width", "height")}
    stroke = {k: v for k, v in image.attrib.items() if k.startswith("stroke")}
    outline = ET.Element(f"{_S}rect", {**box, "fill": "none", **stroke})
    clip = (image.get("clip-path") or "")[5:-1]
    for path in root.iter(f"{_S}clipPath"):
        if path.get("id") == clip and (corner := path.find(f"{_S}rect")) is not None:
            outline.set("rx", corner.get("rx", "0"))
    return outline


def draw_text_boxes(root: ET.Element) -> None:
    """Use the section's existing wrapping and list markers in the slide picture."""
    for index, node in enumerate(root):
        if node.tag == _S + "g":
            draw_text_boxes(node)
        if node.tag != _S + "text" or svg_box.EXTENT not in node.attrib:
            continue
        try:
            box = svg_box.plan_box(node, PageReport("view"))
        except (KeyError, ValueError):
            continue
        group = _text_group(box)
        group.set("transform", f"scale({1 / _PAGE_PX})")
        if node.get("id"):
            group.set("id", node.attrib["id"])
        root[index] = group


def _text_group(box: TextBox) -> ET.Element:
    x, y, width, height = box.box
    group = ET.Element(f"{_S}g")
    if box.shadow:
        ident = f"shadow-{x:g}-{y:g}"
        effect = ET.SubElement(ET.SubElement(group, f"{_S}defs"), f"{_S}filter", id=ident)
        ET.SubElement(
            effect,
            f"{_S}feDropShadow",
            {
                "dx": f"{box.shadow.dx:g}",
                "dy": f"{box.shadow.dy:g}",
                "stdDeviation": f"{box.shadow.blur / 2:g}",
                "flood-color": f"#{box.shadow.colour}",
                "flood-opacity": f"{box.shadow.opacity:g}",
            },
        )
        group.set("filter", f"url(#{ident})")
    if box.fill:
        ET.SubElement(
            group,
            f"{_S}rect",
            _num(x=x, y=y, width=width, height=height) | {"fill": f"#{box.fill}"},
        )
    inner = width - 2 * box.padding
    spacing = box.line_height or NORMAL_LINE_HEIGHT
    used = text_height(box.paragraphs, float("inf") if box.nowrap else inner, box.line_height)
    top = y + box.padding + (height - 2 * box.padding - used) * _SHIFT[box.anchor]
    if box.paragraphs:
        top += _first_line_shift(box, inner)
    for number, paragraph in enumerate(box.paragraphs, start=1):
        if number > 1:
            top += paragraph.space_before
        pitch = paragraph.size * spacing
        broken = _hard_lines(paragraph) if box.nowrap else lines(paragraph, inner)
        left = x + box.padding
        if box.bullets:
            marker = "•" if box.bullets == "bullet" else f"{number}."
            first = paragraph.runs[0] if paragraph.runs else None
            group.append(_line(left, top, pitch, "start", [(marker, first)] if first else []))
        for line in broken:
            anchor = _ANCHOR[box.align]
            at = {
                "start": left + paragraph.indent,
                "middle": left + paragraph.indent + (inner - paragraph.indent) / 2,
                "end": left + inner,
            }[anchor]
            group.append(_line(at + _page_nudge(box), top, pitch, anchor, line))
            top += pitch
    return group


def _page_nudge(box: TextBox) -> float:
    """The emitter gives an SVG page's text a frame a little wider than the text on both sides.
    The page drew the text itself, so the drawing of the converted page leaves that room out, or
    every text on the slide would move at its first edit."""
    if not box.nowrap or not box.paragraphs or box.align not in _ROOM_SIDE:
        return 0.0
    room = text_frame_room(box.paragraphs[0].size / _PAGE_PX) * _PAGE_PX
    return room * _ROOM_SIDE[box.align]


def _first_line_shift(box: TextBox, inner: float) -> float:
    """How far the lines move so the first baseline lands where PowerPoint puts it (the emitter's
    rule, which placed a converted page's box from its text's baseline) rather than where this
    drawing's even spacing would."""
    first = box.paragraphs[0]
    first_line = (_hard_lines(first) if box.nowrap else lines(first, inner) or [[]])[0]
    runs = [
        {
            "text": text,
            "font_size": run.font.size / _PAGE_PX,
            "font_family": run.font.family,
            "font_weight": "700" if run.font.bold else "400",
            "font_style": "italic" if run.font.italic else "normal",
        }
        for text, run in first_line
        if text.strip()
    ]
    if not runs:
        return 0.0
    spacing = first.size * box.line_height / _PAGE_PX if box.line_height is not None else None
    baseline = _PAGE_PX * drawingml_text_baseline_offset(
        runs,
        parse_font_family(str(runs[0]["font_family"])),
        default_size=first.size / _PAGE_PX,
        line_spacing_px=spacing,
    )
    size = max(run.font.size for _text, run in first_line)
    pitch = first.size * (box.line_height or NORMAL_LINE_HEIGHT)
    return baseline - (pitch / 2 + size * _BASELINE)


def _hard_lines(paragraph: Paragraph) -> list[list[tuple[str, Run]]]:
    """The paragraph's lines where only its own line breaks end them (a converted page's text)."""
    found: list[list[tuple[str, Run]]] = [[]]
    for run in paragraph.runs:
        for i, piece in enumerate(run.text.split("\n")):
            if i:
                found.append([])
            if piece:
                found[-1].append((piece, run))
    return found


def _line(
    x: float, top: float, pitch: float, anchor: str, pieces: list[tuple[str, Run]]
) -> ET.Element:
    size = max((run.font.size for _text, run in pieces), default=0.0)
    text = ET.Element(
        f"{_S}text",
        _num(x=x, y=top + pitch / 2 + size * _BASELINE) | {"text-anchor": anchor},
    )
    text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for words, run in pieces:
        span = ET.SubElement(text, f"{_S}tspan", _run_attributes(run))
        span.text = words.replace("\n", " ")
    return text


def _run_attributes(run: Run) -> dict[str, str]:
    font = run.font
    attributes = {
        "font-family": font.family,
        "font-size": f"{font.size:g}",
        "fill": f"#{run.colour}",
    }
    if font.bold:
        attributes["font-weight"] = "700"
    if font.italic:
        attributes["font-style"] = "italic"
    if font.tracking:
        attributes["letter-spacing"] = f"{font.tracking:g}"
    if run.underline:
        attributes["text-decoration"] = "underline"
    return attributes


def _num(**values: float) -> dict[str, Any]:
    return {name: f"{value:g}" for name, value in values.items()}
