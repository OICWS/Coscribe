"""Compare a saved drawing with the drawing a page made.

PowerPoint 16.0 build 20326 rewrote all eight slides of a model-authored
quarterly review on save (#2083). Recognise the specific rewrites measured
there, on a private copy. No normalised XML ever goes back to the file.

This describes drawing content and where each relationship points. It says
nothing about the bytes behind those links, the theme or the archive. Those
retain their own checks even on a slide with a matching drawing.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .xmlns import A_NS, P_NS, R_NS

_A = f"{{{A_NS}}}"
_P = f"{{{P_NS}}}"
_ID = f"{{{R_NS}}}id"
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A16 = "{http://schemas.microsoft.com/office/drawing/2014/main}"
_LINKS = etree.XPath("descendant-or-self::*[@r:*]", namespaces={"r": R_NS})
_BLANK = etree.fromstring(
    f'<a:xfrm xmlns:a="{A_NS}"><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
)


def _same(a: Any, b: Any) -> bool:
    """An exact subtree, regardless of prefix or attribute order."""
    return (
        a.tag == b.tag
        and a.attrib == b.attrib
        and a.text == b.text
        and a.tail == b.tail
        and len(a) == len(b)
        and all(_same(x, y) for x, y in zip(a, b, strict=True))
    )


def _table_ids(table: Any) -> None:
    for path, field, start, uri in (
        (f"{_A}tblGrid/{_A}gridCol", "colId", 20000, "{9D8B030D-6E8A-4147-A177-3AD203B41FA5}"),
        (_A + "tr", "rowId", 10000, "{0D108BD9-81ED-4DB2-BD59-A6C34878D82A}"),
    ):
        for i, node in enumerate(table.iterfind(path)):
            if not len(node) or node[-1].tag != _A + "extLst":
                continue
            ids = etree.Element(_A + "extLst")
            ext = etree.SubElement(ids, _A + "ext", uri=uri)
            etree.SubElement(ext, _A16 + field, val=str(start + i))
            if _same(node[-1], ids):
                node.remove(node[-1])
    # Only the empty properties at the start of a table cell paragraph disappeared.
    for para in table.iterfind(f"{_A}tr/{_A}tc/{_A}txBody/{_A}p"):
        if len(para) and _same(para[0], etree.Element(_A + "pPr")):
            para.remove(para[0])


def _relationships(tree: Any, slide: Any) -> list[tuple[str, str, str, bool]]:
    """Office swapped chart and notes IDs. Follow references, including their type and target."""
    rels = slide.part.rels
    # Only disregard a number when every use of it has been accounted for.
    numbers = {
        r.rId
        for r in rels.values()
        if not r.is_external and r.reltype in (RT.CHART, RT.NOTES_SLIDE)
    }
    refs = []
    for node in _LINKS(tree) if numbers else ():
        for name, value in node.attrib.items():
            if value not in numbers or not name.startswith(f"{{{R_NS}}}"):
                continue
            if name == _ID and node.tag == _C + "chart" and rels[value].reltype == RT.CHART:
                refs.append((node, value))
            else:
                numbers.discard(value)
    for chart, key in refs:
        if key in numbers:
            chart.set(_ID, rels[key].target_ref)
    return sorted(
        ("" if r.rId in numbers else r.rId, r.reltype, r.target_ref, r.is_external)
        for r in rels.values()
    )


def shape_keys(slide: Any) -> list[str]:
    """A default shape name and ID recur on unrelated slides.

    Keep evidence for a text change in the same frame and for a move with
    the same content. Neither signature can authorise a source edit.
    """
    keys = []
    for shape in slide.shapes:
        if not shape.name:
            continue
        body = deepcopy(shape._element)
        identity = [shape.shape_id, body.tag, shape.name]
        for frame in body.xpath("./p:spPr/a:xfrm|./p:grpSpPr/a:xfrm|./p:xfrm"):
            if frame.find(_A + "off") is not None and frame.find(_A + "ext") is not None:
                digest = hashlib.sha256(json.dumps(identity).encode())
                digest.update(etree.tostring(frame))
                keys.append(digest.hexdigest())
            frame.getparent().remove(frame)
        keys.append(hashlib.sha256(etree.tostring(body)).hexdigest())
    return keys


def drawing_digest(slide: Any) -> str:
    return _digest(slide, str(slide.part.partname))


def source_drawing(slide: Any, entry: dict[str, Any]) -> str | None:
    """Project a proven PowerPoint ID back to the member it occupied at build time.

    An insertion can move slide2.xml to slide3.xml. The current relationship and
    member are verified separately and preserved by the package writer. Keep
    the ID, canvas, full drawing and every drawing relationship in the digest.
    """
    if "powerpoint_id" not in entry and "slide_part" not in entry:
        # Before separate IDs were recorded, the full drawing proof already
        # included both the native ID and the original part. A blank generated
        # deck starts at ID 256. Try its old name only as input to that proof.
        actual = drawing_digest(slide)
        member = f"/ppt/slides/slide{slide.slide_id - 256 + 1}.xml"
        if member == str(slide.part.partname) or actual == entry.get("drawing"):
            return actual
        return _digest(slide, member)
    if entry.get("powerpoint_id") != slide.slide_id or not entry.get("slide_part"):
        return None
    return _digest(slide, entry["slide_part"])


def _digest(slide: Any, member: str) -> str:
    tree = deepcopy(slide.element)
    frame = tree.find(f"{_P}cSld/{_P}spTree/{_P}grpSpPr/{_A}xfrm")
    if frame is not None and _same(frame, _BLANK):
        frame.getparent().remove(frame)
    for table in tree.iter(_A + "tbl"):
        _table_ids(table)
    links = _relationships(tree, slide)
    # PowerPoint can change the canvas without touching any slide part.
    # Keep the exact EMU dimensions used by the page save check.
    deck = slide.part.package.presentation_part.presentation
    key = [
        "drawing-v1",
        deck.slide_width,
        deck.slide_height,
        slide.slide_id,
        member,
        links,
    ]
    digest = hashlib.sha256(json.dumps(key, separators=(",", ":")).encode())
    try:
        digest.update(etree.tostring(tree, method="c14n"))
    except etree.C14NError:
        # A relative property namespace has no canonical form. Keep the
        # more restrictive byte comparison and still let the panel open.
        digest.update(b"raw\0" + etree.tostring(tree))
    return digest.hexdigest()
