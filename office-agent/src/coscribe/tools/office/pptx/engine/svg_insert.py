"""Prove an appended text box against both the submitted section and its native shape."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx import convert_page, svg_box
from coscribe_pptx.section_format import parse_section, text_element
from coscribe_pptx.sections import project_section
from coscribe_pptx.text_box import run_language
from coscribe_pptx.verification import VerificationError
from lxml import etree

from .object_ids import bind_ids
from .svg_objects import Change, Changed
from .svg_text import canonical, parse


@dataclass(frozen=True)
class Insertion:
    svg: str
    key: str
    shape: Any


def _remaining(section: etree._Element, before: etree._Element, key: str) -> bool:
    """The browser can append after notes. The page always writes notes last."""
    added = [n for n in section if n.get("id") == key]
    if len(added) != 1 or added[0].tag != "p" or (added[0].tail or "").strip():
        return False
    if [n for n in section if n.tag != "aside"][-1] is not added[0]:
        return False
    section.remove(added[0])
    return canonical(section) == canonical(before)


def project(
    page: Path, identity: str, original: str, submitted: str, root: Path, scale: float
) -> Insertion | None:
    before, after = parse(original), parse(submitted)
    if len(after) != len(before) + 1:
        return None
    old, _ = bind_ids(before, identity)
    new = [n for n in after if n.tag != "aside" and n.get("id") not in old]
    if len(new) != 1 or not (key := new[0].get("id")) or not _remaining(after, before, key):
        return None
    svg = parse(page.read_text(encoding="utf-8"))
    if any(n.get("id") == key for n in svg.iter()):
        return None
    section = parse_section(submitted)
    element, style = section.elements[-1]
    if element.get("id") != key:
        return None
    node = svg_box.from_paragraph(element, style, section, scale)
    if node is None:
        return None
    svg.append(parse(ET.tostring(node, encoding="unicode")))
    result = etree.tostring(svg, encoding="unicode")
    rendered, _ = convert_page(result, svg_dir=page.parent, resource_root=root)
    made = parse(rendered)
    bind_ids(made, identity)
    if not _remaining(made, before, key):
        return None
    projected = parse_section(rendered)
    if text_element(*projected.elements[-1], projected) != text_element(element, style, section):
        return None
    # Project just the requested paragraph through the section writer. Comparing
    # the two views alone would miss a misplaced or differently styled PPTX box.
    single = deepcopy(section)
    single.elements = [(element, style)]
    single.notes = []
    slide, keys = project_section(single, root, page.parent, None)
    if list(keys.values()) != [key] or len(slide.shapes) != 1:
        return None
    return Insertion(result, key, slide.shapes[0].element)


class Retyped(Change):
    """Only words and their derived proofing language can differ. A wrapping
    box keeps the exact original frame even when the new words are longer.
    """

    def apply(self, shape: Any) -> None:
        words = shape.xpath("./p:txBody/a:p/a:r/a:t")
        styles = shape.xpath("./p:txBody/a:p/a:r/a:rPr")
        ends = shape.xpath("./p:txBody/a:p/a:endParaRPr")
        if not self.words or len(words) != 1 or len(styles) != 1 or len(ends) != 1:
            raise VerificationError("PowerPoint save refused, unexpected text box.")
        words[0].text = self.words[0]
        for run in (styles[0], ends[0]):
            run.set("lang", run_language(self.words[0]))


def retype(
    page: Path, identity: str, original: str, submitted: str, root: Path, scale: float
) -> Changed | None:
    """Typing can be queued before the panel has read back the inserted box.
    The panel still has implicit defaults and may have appended it after notes.
    Compare its entire resolved paragraph and prove everything else unchanged.
    """
    raw = page.read_text(encoding="utf-8")
    if svg_box.EXTENT not in raw:
        return None
    before, after = parse(original), parse(submitted)
    bind_ids(before, identity)
    elements = [n for n in after if n.tag != "aside"]
    if not elements:
        return None
    target = elements[-1]
    key, words = target.get("id"), target.text
    if not key or not words or len(target) or set(target.attrib) != {"id", "style"}:
        return None
    old = [n for n in before if n.get("id") == key and n.tag == "p"]
    if len(old) != 1 or len(old[0]) or old[0].text == words:
        return None
    previous = deepcopy(before)
    previous.remove(next(n for n in previous if n.get("id") == key))
    if not _remaining(after, previous, key):
        return None
    svg = parse(raw)
    nodes = [n for n in svg.iter() if n.get("id") == key]
    if len(nodes) != 1 or svg_box.EXTENT not in nodes[0].attrib or len(nodes[0]):
        return None
    if nodes[0].tag != svg_box.SVG + "text" or nodes[0].text != old[0].text:
        return None
    nodes[0].text = old[0].text = words
    result = etree.tostring(svg, encoding="unicode")
    rendered, _ = convert_page(result, svg_dir=page.parent, resource_root=root)
    made = parse(rendered)
    bind_ids(made, identity)
    if canonical(made) != canonical(before):
        return None
    actual, wanted = parse_section(rendered), parse_section(submitted)
    if any(s.elements[-1][0].get("id") != key for s in (actual, wanted)):
        return None
    text = text_element(*actual.elements[-1], actual)
    if text != text_element(*wanted.elements[-1], wanted):
        return None
    change = Retyped(key, text.box, text.box, (words,), is_text=True)
    return Changed(result, raw, (change,), scale)
