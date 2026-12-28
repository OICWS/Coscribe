"""Save the fixed layouts offered by New slide in the same units as a generated page."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx import section_objects, svg_box
from coscribe_pptx.compiler import EMU_PER_PX, SVG_NS, PageReport, add_page
from coscribe_pptx.section_format import PAGE_SIZES, TEXT_TAGS, Section
from coscribe_pptx.sections import PAGE_CANVAS, plan_element
from coscribe_pptx.text_box import EMU_PER_PX as SECTION_EMU_PER_PX
from pptx import Presentation

from .panel_check import dependencies_of, same_slide

_SCALE = EMU_PER_PX / SECTION_EMU_PER_PX
_S = f"{{{SVG_NS}}}"


def _draw(section: Section, size: tuple[int, int]) -> str | None:
    if (
        section.template_binding
        or section.transition
        or section.unplaced
        or any(n.stack for n in section.nodes)
    ):
        return None
    width, height = size
    root = ET.Element(_S + "svg", viewBox=f"0 0 {width} {height}")
    if section.background:
        ET.SubElement(
            root, _S + "rect", width=str(width), height=str(height), fill=f"#{section.background}"
        )
    for elem, style in section.elements:
        if elem.tag in TEXT_TAGS:
            node = svg_box.from_paragraph(elem, style, section, _SCALE)
            if node is None:
                return None
        elif elem.tag == "table":
            node = section_objects.table(elem, style, 1 / _SCALE, section.font)
        elif (
            elem.tag == "x-shape"
            and elem.get("data-shape") == "rect"
            and set(style.values) <= {"left", "top", "width", "height", "background"}
        ):
            _, (node, _) = plan_element(
                elem, style, section, ET.Element("svg"), PageReport("layout")
            )
            for attribute in ("x", "y", "width", "height"):
                node.set(attribute, f"{float(node.attrib[attribute]) / _SCALE:.14g}")
        else:
            return None
        root.append(node)
    if section.notes:
        ET.SubElement(root, _S + "desc", id="notes").text = "\n".join(section.notes)
    return ET.tostring(root, encoding="unicode")


def inserted_page(
    section: Section, prs: Any, expected: Any, root: Path, folder: Path
) -> str | None:
    size = (prs.slide_width // EMU_PER_PX, prs.slide_height // EMU_PER_PX)
    if size not in (PAGE_CANVAS, *PAGE_SIZES.values()) or size != (
        section.page_size or PAGE_CANVAS
    ):
        return None
    svg = _draw(section, size)
    if svg is None:
        return None
    trial = Presentation()
    report, _ = add_page(trial, "insert.svg", svg, None, root, folder, [])
    if report.errors:
        return None
    made = trial.slides[0]
    if not same_slide(expected.part.blob, made.part.blob, 1):
        return None
    if dependencies_of(expected.part, 1) != dependencies_of(made.part, 1):
        return None
    return svg
