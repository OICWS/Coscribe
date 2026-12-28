"""A wrapping SVG text box. Its origin is x/y, its extent is independent of the glyphs."""

from __future__ import annotations

from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from ._native_svg.svg_to_pptx.drawingml.context import ShapeResult
from .section_format import Section, Style, parse_section, text_element
from .text_box import TextBox, text_box_xml

if TYPE_CHECKING:
    from .compiler import PageReport

EXTENT = "data-text-box"
SVG = "{http://www.w3.org/2000/svg}"
_ANCHORS = {"l": ("start", 0.0), "ctr": ("middle", 0.5), "r": ("end", 1.0)}
_KINDS = {"p", "h1", "h2", "h3", "ul"}


def from_paragraph(
    element: ET.Element, style: Style, section: Section, scale: float
) -> ET.Element | None:
    """Use resolved values so a new box won't pick up inherited paint."""
    if (
        element.tag not in _KINDS
        or set(element.attrib) - {"id", "style"}
        or set(style.values)
        - {
            "left",
            "top",
            "width",
            "height",
            "font-size",
            "font-family",
            "color",
            "font-weight",
            "text-align",
            "letter-spacing",
        }
    ):
        return None
    if element.tag == "ul":
        if not len(element) or any(len(li) or not (li.text or "").strip() for li in element):
            return None
    elif len(element) or not (element.text or "").strip():
        return None
    text = text_element(element, style, section)
    if text.align not in _ANCHORS or not text.paragraphs or text.line_height is None:
        return None
    if any(len(p.runs) != 1 for p in text.paragraphs):
        return None
    run = text.paragraphs[0].runs[0]
    # SVG x/y locates the baseline at the text anchor. Keep just one position
    # on the page. The panel measures from the top left of the same frame.
    anchor, fraction = _ANCHORS[text.align]
    left, top, width, height = text.box
    x, y, w, h = (
        f"{v / scale:.14g}" for v in (left + width * fraction, top + run.font.size, width, height)
    )
    node = ET.Element(
        SVG + "text",
        {
            "x": x,
            "y": y,
            EXTENT: f"{w} {h}",
            "text-anchor": anchor,
            "fill": f"#{run.colour}",
            "font-family": run.font.family,
            "font-size": f"{run.font.size / scale:.14g}",
            "data-line-height": str(text.line_height),
        },
    )
    if text.name:
        node.set("id", text.name)
    if element.tag != "p":
        node.set("data-text-role", element.tag)
    if run.font.bold:
        node.set("font-weight", "bold")
    if run.font.tracking:
        node.set("letter-spacing", f"{run.font.tracking / scale:.14g}")
    if element.tag == "ul":
        for i, li in enumerate(element):
            child = ET.SubElement(node, SVG + "tspan", x=x)
            if i:
                step = run.font.size * text.line_height + text.paragraphs[i].space_before
                child.set("dy", f"{step / scale:.12g}")
            child.text = li.text
    else:
        node.text = element.text
    return node


def paragraph(node: ET.Element, scale: float, *, native: bool = False) -> str:
    """Expose the actual user-sized box, including space below its first line."""
    role = node.get("data-text-role", "p")
    if role not in _KINDS or (len(node) and role != "ul"):
        raise ValueError("unexpected text box content")
    width, height = node.attrib[EXTENT].split()
    anchor = node.attrib["text-anchor"]
    align, offset = {"start": ("left", 0.0), "middle": ("center", 0.5), "end": ("right", 1.0)}[
        anchor
    ]

    def px(value: str | float) -> str:
        return f"{float(value) * scale:.12g}px"

    style = {
        "left": px(float(node.attrib["x"]) - float(width) * offset),
        "top": px(float(node.attrib["y"]) - float(node.attrib["font-size"])),
        "width": px(width),
        "height": px(height),
        "font-size": px(node.attrib["font-size"]),
        "font-family": node.attrib["font-family"],
        "color": node.attrib["fill"],
        "text-align": align,
        "line-height": node.attrib["data-line-height"],
    }
    if node.get("font-weight"):
        style["font-weight"] = node.attrib["font-weight"]
    if node.get("letter-spacing"):
        style["letter-spacing"] = px(node.attrib["letter-spacing"])
    # Section headings have distinct default native names. The editor edits
    # all SVG text as paragraphs with resolved font and spacing.
    tag = role if native or role == "ul" else "p"
    elem = ET.Element(tag, style=";".join(f"{k}:{v}" for k, v in style.items()))
    if node.get("id"):
        elem.set("id", node.attrib["id"])
    if role == "ul":
        for line in node:
            if line.tag != SVG + "tspan" or len(line):
                raise ValueError("unexpected list item")
            ET.SubElement(elem, "li").text = line.text
    else:
        elem.text = node.text
    return ET.tostring(elem, encoding="unicode")


def plan_box(node: ET.Element, report: PageReport) -> TextBox:
    # Sections also use the SVG compiler for drawings. Load their text planner only here.
    from .sections import plan_element

    # Physical page pixels are 96 dpi, section pixels 144 dpi.
    section = parse_section(f"<section>{paragraph(node, 1.5, native=True)}</section>")
    ((elem, style),) = section.elements
    _, box = plan_element(elem, style, section, ET.Element("svg"), report)
    if not isinstance(box, TextBox):
        raise ValueError("expected a text box")
    return box


def convert(node: ET.Element, ident: int, report: PageReport) -> ShapeResult:
    box = plan_box(node, report)
    box.shape_id = ident
    return ShapeResult(text_box_xml(box))
