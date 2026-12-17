"""Project generated source nodes onto the actual members emitted by section conversion."""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

from . import native
from ._native_svg.svg_to_pptx.drawingml import utils
from ._native_svg.svg_to_pptx.drawingml.context import ConvertContext
from .compiler import _TRANSLATE_SCALE
from .page_icons import anonymous_key, change_symbol, source_symbols
from .selection import IDENTITY, Box, Matrix, SelectionNode, bounds, compose
from .svg_to_section import _NON_VISUAL, _SHAPE_ATTRS, _bounds, _convert, _local, _size


@dataclass(frozen=True)
class PageProjection:
    revision: str
    slide_key: str
    width: float
    height: float
    section: str
    tree: tuple[SelectionNode, ...]


def _group_matrix(element: ET.Element) -> Matrix:
    match = _TRANSLATE_SCALE.fullmatch(element.get("transform", ""))
    if not match:
        raise ValueError("unsupported group transform")
    sx = float(match["sx"] or 1)
    sy = float(match["sy"] or sx)
    if not sx or not sy:
        raise ValueError("singular group transform")
    return sx, 0, 0, sy, float(match["tx"] or 0), float(match["ty"] or 0)


def _kind(element: ET.Element) -> str:
    tag = _local(element)
    if tag == "g":
        return native.native_kind(element) or "group"
    if tag == "use" and element.get("data-icon"):
        return "icon"
    if tag in _SHAPE_ATTRS:
        return "shape"
    return {"text": "text", "image": "picture"}.get(tag, "drawing")


def _union(boxes: list[Box]) -> Box | None:
    if not boxes:
        return None
    x = min(b[0] for b in boxes)
    y = min(b[1] for b in boxes)
    return x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y


def inspect_page(
    svg_text: str,
    *,
    slide_key: str,
    svg_dir: Path | None = None,
    resource_root: Path | None = None,
    template: bool = False,
) -> PageProjection:
    """Inspect one SVG revision without saving a conversion or minting persistent IDs."""
    source_ids = [e.get("id") for e in ET.fromstring(svg_text).iter() if e.get("id")]
    if len(set(source_ids)) != len(source_ids):
        raise ValueError("ambiguous generated object identity")
    section, page, writer = _convert(svg_text, svg_dir, resource_root, template)
    revision = hashlib.sha256(svg_text.encode()).hexdigest()
    symbols = source_symbols(svg_text, revision)
    keys: set[str] = set()
    paint: list[int] = []

    def project(
        element: ET.Element,
        parent: str | None,
        path: tuple[int, ...],
        outer: Matrix,
        inherited: int | None,
        style: ConvertContext,
    ) -> list[SelectionNode]:
        name = element.get("id")
        if name:
            key = "svg:" + name
        else:
            # A sibling's whitespace belongs to the container, not the symbol.
            source = copy.copy(element)
            source.tail = None
            key = anonymous_key(revision, parent, ET.tostring(source))
        if key in keys:
            raise ValueError("ambiguous generated object identity")
        keys.add(key)
        kind = _kind(element)
        member = writer.origins.get(element, inherited)
        matrix = IDENTITY
        descendants: list[SelectionNode] = []
        if kind == "group":
            matrix = _group_matrix(element)
            # Geometry is composed below. Only paint and typography inherit here.
            inner = style.child(style_overrides=utils._extract_inheritable_styles(element))
            visual = [c for c in element if _local(c) not in _NON_VISUAL]
            for i, child in enumerate(visual):
                descendants.extend(
                    project(child, key, (*path, i), compose(outer, matrix), member, inner)
                )
        if descendants:
            direct = [n for n in descendants if n.parent == key]
            members = tuple(dict.fromkeys(i for node in direct for i in node.members))
            box = _union([bounds(n.local_box, n.transform) for n in direct if n.local_box])
        else:
            if member is None:
                raise ValueError("source has no converted member")
            members = (member,)
            paint.append(member)
            if kind == "icon":
                size = float(element.get("width", element.get("height", "24")))
                box = (float(element.get("x", "0")), float(element.get("y", "0")), size, size)
            else:
                box = _bounds(element, style)
        world = bounds(box, compose(outer, matrix)) if box else None
        refusal: str | None = "read_only"
        if kind == "icon":
            symbol = symbols.get(key)
            if template:
                refusal = "template"
            elif symbol is None or symbol.parent != parent:
                refusal = "unverified_source"
            else:
                refusal = symbol.refusal
        node = SelectionNode(
            key,
            parent,
            kind,
            "page",
            key,
            path,
            box,
            matrix,
            world,
            actions=() if refusal else ("move", "tint", "delete"),
            refusal=refusal,
            members=members,
        )
        return [node, *descendants]

    nodes = []
    visual = (c for c in page if _local(c) not in _NON_VISUAL)
    for index, element in enumerate(visual):
        nodes.extend(project(element, None, (index,), IDENTITY, None, writer.ctx))
    if paint != sorted(paint):
        raise ValueError("section conversion changes source paint order")
    width, height = _size(page)
    return PageProjection(revision, slide_key, width, height, section, tuple(nodes))


def edit_page_icon(
    svg_text: str,
    *,
    slide_key: str,
    expected_revision: str,
    key: str,
    action: str,
    x: float | None = None,
    y: float | None = None,
    color: str | None = None,
    svg_dir: Path | None = None,
    resource_root: Path | None = None,
) -> tuple[str, str | None]:
    """Apply one permitted operation. Positions use the parent group's SVG units."""
    if hashlib.sha256(svg_text.encode()).hexdigest() != expected_revision:
        raise ValueError("stale page revision")
    page = inspect_page(svg_text, slide_key=slide_key, svg_dir=svg_dir, resource_root=resource_root)
    node = next((n for n in page.tree if n.key == key), None)
    if node is None or action not in node.actions:
        raise ValueError("unsupported icon target or action")
    symbol = source_symbols(svg_text, page.revision)[key]
    updated, remap = change_symbol(symbol, key, action, x, y, color)
    # A deletion may affect how the converter splits a group. Check its paint order again.
    after = inspect_page(updated, slide_key=slide_key, svg_dir=svg_dir, resource_root=resource_root)
    if remap and not any(n.key == remap and n.actions for n in after.tree):
        raise ValueError("lost icon mapping")
    return updated, remap
