"""Resolve slide coordinates on the checker’s in-memory copy of a presentation."""

from __future__ import annotations

import math
from typing import Any

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
# Where each kind of shape keeps its own place.
_OWN_XFRM = {
    f"{_P}sp": f"{_P}spPr/{_A}xfrm",
    f"{_P}pic": f"{_P}spPr/{_A}xfrm",
    f"{_P}cxnSp": f"{_P}spPr/{_A}xfrm",
    f"{_P}grpSp": f"{_P}grpSpPr/{_A}xfrm",
    f"{_P}graphicFrame": f"{_P}xfrm",
}


def place_shapes(slide: Any) -> None:
    """Resolve placeholder geometry from the layout and group coordinates from their parents."""
    for shape in slide.placeholders:
        place = (shape.left, shape.top, shape.width, shape.height)
        if None not in place:
            shape.left, shape.top, shape.width, shape.height = place
    for group in slide.shapes._spTree.iterchildren(f"{_P}grpSp"):
        _flatten(group)


def _flatten(group: Any) -> None:
    """Move every shape inside `group` from the group's own coordinates onto its parent's, as
    PowerPoint draws it: scaled and moved from the child frame to the group's box, then flipped
    and turned about the box's centre. Inner groups go first, so their shapes are already in this
    group's coordinates; a group without a place of its own leaves them where they are."""
    for inner in group.iterchildren(f"{_P}grpSp"):
        _flatten(inner)
    xfrm = group.find(f"{_P}grpSpPr/{_A}xfrm")
    box = _box_of(xfrm)
    if box is None:
        return
    frame = _box_of(xfrm, "chOff", "chExt") or box
    for element in group.iterdescendants(*_OWN_XFRM):
        shape_xfrm = element.find(_OWN_XFRM[element.tag])
        place = _box_of(shape_xfrm)
        if place is not None:
            _set_box(shape_xfrm, _placed(place, frame, box, xfrm))


def _box_of(xfrm: Any, off: str = "off", ext: str = "ext") -> tuple[float, ...] | None:
    o = xfrm.find(f"{_A}{off}") if xfrm is not None else None
    e = xfrm.find(f"{_A}{ext}") if xfrm is not None else None
    if o is None or e is None:
        return None
    return (int(o.get("x")), int(o.get("y")), int(e.get("cx")), int(e.get("cy")))


def _placed(
    place: tuple[float, ...], frame: tuple[float, ...], box: tuple[float, ...], xfrm: Any
) -> tuple[float, ...]:
    """A shape's box in the group's frame, as a box on the group's parent. A turned shape keeps
    its size around its moved centre, as the checker reads any turned shape."""
    sx = box[2] / frame[2] if frame[2] else 1.0
    sy = box[3] / frame[3] if frame[3] else 1.0
    width, height = place[2] * sx, place[3] * sy
    x = box[0] + (place[0] - frame[0]) * sx + width / 2
    y = box[1] + (place[1] - frame[1]) * sy + height / 2
    gx, gy = box[0] + box[2] / 2, box[1] + box[3] / 2
    if xfrm.get("flipH") in ("1", "true"):
        x = 2 * gx - x
    if xfrm.get("flipV") in ("1", "true"):
        y = 2 * gy - y
    turn = math.radians(int(xfrm.get("rot", 0)) / 60000)
    if turn:
        dx, dy = x - gx, y - gy
        x = gx + dx * math.cos(turn) - dy * math.sin(turn)
        y = gy + dx * math.sin(turn) + dy * math.cos(turn)
    return (x - width / 2, y - height / 2, width, height)


def _set_box(xfrm: Any, box: tuple[float, ...]) -> None:
    off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
    off.set("x", str(round(box[0])))
    off.set("y", str(round(box[1])))
    ext.set("cx", str(round(box[2])))
    ext.set("cy", str(round(box[3])))
