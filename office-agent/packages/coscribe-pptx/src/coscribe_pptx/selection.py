"""Read-only selection geometry. Members are conversion evidence, never object IDs."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ._placement import _OWN_XFRM, _box_of

Box = tuple[float, float, float, float]
Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1, 0, 0, 1, 0, 0)


@dataclass(frozen=True)
class SelectionNode:
    """Parent keys form a tree in source paint order, scoped to one slide and revision.

    transform maps local coordinates to the parent. A missing box cannot be hit by position.
    actions are writes, independent of whether the node can be inspected.
    """

    key: str
    parent: str | None
    kind: str
    owner: str
    source_ref: str
    paint_path: tuple[int, ...]
    local_box: Box | None
    transform: Matrix
    world_box: Box | None
    actions: tuple[str, ...] = ()
    refusal: str | None = None
    members: tuple[int, ...] = ()


def compose(outer: Matrix, inner: Matrix) -> Matrix:
    a, b, c, d, x, y = outer
    e, f, g, h, u, v = inner
    return (
        a * e + c * f,
        b * e + d * f,
        a * g + c * h,
        b * g + d * h,
        a * u + c * v + x,
        b * u + d * v + y,
    )


def bounds(box: Box, matrix: Matrix) -> Box:
    left, top, width, height = box
    a, b, c, d, x, y = matrix
    xs, ys = zip(
        *(
            (a * u + c * v + x, b * u + d * v + y)
            for u in (left, left + width)
            for v in (top, top + height)
        ),
        strict=True,
    )
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _geometry(shape: Any, group: bool) -> tuple[Box | None, Matrix]:
    el = shape._element
    xfrm = el.find(_OWN_XFRM[el.tag]) if el.tag in _OWN_XFRM else None
    box = _box_of(xfrm)
    if xfrm is None or box is None:
        if shape.is_placeholder:
            # The placeholder getters fall back to layout geometry without adding an xfrm.
            inherited = (shape.left, shape.top, shape.width, shape.height)
            if None not in inherited:
                return inherited, IDENTITY
        return None, IDENTITY
    x, y, w, h = box
    frame = _box_of(xfrm, "chOff", "chExt") if group else None
    u, v, width, height = frame or box
    if frame and not all((width, height, w, h)):
        raise ValueError("singular native group transform")
    sx, sy = (w / width, h / height) if frame else (1.0, 1.0)
    if xfrm.get("flipH") in ("1", "true"):
        sx = -sx
    if xfrm.get("flipV") in ("1", "true"):
        sy = -sy
    angle = math.radians(int(xfrm.get("rot", 0)) / 60000)
    co, sn = math.cos(angle), math.sin(angle)
    # Map the child frame's centre to the outer centre, flipping before rotation.
    a, b, c, d = co * sx, sn * sx, -sn * sy, co * sy
    cx, cy = u + width / 2, v + height / 2
    return (u, v, width, height), (
        a,
        b,
        c,
        d,
        x + w / 2 - a * cx - c * cy,
        y + h / 2 - b * cx - d * cy,
    )


def native_tree(slide: Any, actions: dict[int, tuple[str, ...]]) -> tuple[SelectionNode, ...]:
    ids = Counter(int(i) for i in slide._element.xpath(".//p:cNvPr/@id"))
    if any(n != 1 for n in ids.values()):
        raise ValueError("ambiguous native shape ID")
    nodes: list[SelectionNode] = []

    def walk(
        shapes: Iterable[Any], parent: str | None, path: tuple[int, ...], outer: Matrix
    ) -> None:
        for index, shape in enumerate(shapes):
            number = shape.shape_id
            key = f"native:{number}"
            order = (*path, index)
            tag = shape._element.tag.rsplit("}", 1)[-1]
            group = tag == "grpSp"
            kind = {"grpSp": "group", "pic": "picture", "sp": "shape", "cxnSp": "connector"}.get(
                tag, tag
            )
            box, local = _geometry(shape, group)
            world = compose(outer, local)
            grouped = group or parent is not None
            allowed = () if grouped else actions[number]
            reason = "group_patch_unsupported" if grouped else None if allowed else "read_only"
            nodes.append(
                SelectionNode(
                    key,
                    parent,
                    kind,
                    "slide",
                    f"cNvPr:{number}",
                    order,
                    box,
                    local,
                    bounds(box, world) if box else None,
                    allowed,
                    reason,
                )
            )
            if group:
                walk(shape.shapes, key, order, world)

    walk(slide.shapes, None, (), IDENTITY)
    return tuple(nodes)
