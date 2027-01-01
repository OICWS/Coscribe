"""A wrapping SVG text box. Its origin is x/y, its extent is independent of the glyphs."""

from __future__ import annotations

from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from ._native_svg.svg_to_pptx.drawingml.context import ConvertContext, ShapeResult
from ._native_svg.svg_to_pptx.drawingml.utils import parse_transform_operations
from .section_format import Section, SectionError, Style, parse_section, text_element
from .text_box import EMU_PER_PX, TextBox, text_box_xml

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


def paragraph(node: ET.Element, scale: float, ctx: ConvertContext, *, native: bool = False) -> str:
    """Expose the actual user-sized box, including space below its first line."""
    role = node.get("data-text-role", "p")
    if role not in _KINDS:
        raise ValueError("unexpected text box content")
    width, height = node.attrib[EXTENT].split()
    anchor = node.attrib["text-anchor"]
    align, offset = {"start": ("left", 0.0), "middle": ("center", 0.5), "end": ("right", 1.0)}[
        anchor
    ]

    # A text transform acts in local SVG units, before the parent scales each axis.
    x = float(node.attrib["x"]) - float(width) * offset
    y = float(node.attrib["y"]) - float(node.attrib["font-size"])
    for name, args in parse_transform_operations(node.get("transform", "")):
        if name != "translate":
            raise SectionError("a wrapping text box accepts only translate() transforms")
        x += args[0]
        if len(args) == 2:
            y += args[1]

    def px(value: str | float, factor: float, offset: float = 0.0) -> str:
        return f"{(float(value) * factor + offset) * scale:.12g}px"

    style = {
        "left": px(x, ctx.scale_x, ctx.translate_x),
        "top": px(y, ctx.scale_y, ctx.translate_y),
        "width": px(width, ctx.scale_x),
        "height": px(height, ctx.scale_y),
        "font-size": px(node.attrib["font-size"], ctx.scale_y),
        "font-family": node.attrib["font-family"],
        "color": node.attrib["fill"],
        "text-align": align,
        "line-height": node.attrib["data-line-height"],
    }
    if node.get("font-weight"):
        style["font-weight"] = node.attrib["font-weight"]
    if node.get("letter-spacing"):
        style["letter-spacing"] = px(node.attrib["letter-spacing"], ctx.scale_x)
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
        for span in node:
            if (
                span.tag != SVG + "tspan"
                or len(span)
                or set(span.attrib) - {"font-weight", "font-style", "text-decoration", "fill"}
                or span.get("text-decoration", "none") not in {"underline", "none"}
            ):
                raise ValueError("unexpected text box run")
            ink = {
                ("color" if key == "fill" else key): value
                for key, value in span.attrib.items()
                if key != "text-decoration"
            }
            child = ET.SubElement(elem, "span", style=";".join(f"{k}:{v}" for k, v in ink.items()))
            child.tail = span.tail
            if span.get("text-decoration") == "underline":
                child = ET.SubElement(child, "u")
            child.text = span.text
    return ET.tostring(elem, encoding="unicode")


def plan_box(node: ET.Element, report: PageReport, ctx: ConvertContext | None = None) -> TextBox:
    # Sections also use the SVG compiler for drawings. Load their text planner only here.
    from .sections import plan_element

    # Physical page pixels are 96 dpi, section pixels 144 dpi.
    # Browser previews retain their containing groups and already apply their transforms.
    markup = paragraph(node, 1.5, ctx or ConvertContext(defs={}), native=True)
    section = parse_section(f"<section>{markup}</section>")
    ((elem, style),) = section.elements
    _, box = plan_element(elem, style, section, ET.Element("svg"), report)
    if not isinstance(box, TextBox):
        raise ValueError("expected a text box")
    return box


def convert(node: ET.Element, ctx: ConvertContext, report: PageReport) -> ShapeResult:
    box = plan_box(node, report, ctx)
    if node.get("data-shared-script") == "1":
        # Formatting a selection must not retag the words or the paragraph mark.
        plain = ET.Element(node.tag, node.attrib)
        plain.text = "".join(node.itertext())
        (paragraph,) = plan_box(plain, report, ctx).paragraphs
        (box.base_run,) = paragraph.runs
    box.shape_id = ctx.next_id()
    x, y, w, h = (round(v * EMU_PER_PX) for v in box.box)
    return ShapeResult(text_box_xml(box), bounds_emu=(x, y, x + w, y + h))
