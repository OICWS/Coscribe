"""Move an explicit top-level DrawingML frame. Never rewrite its children."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from lxml import etree
from pptx.oxml.simpletypes import ST_Coordinate, ST_PositiveCoordinate

from .xmlns import A_NS, P_NS

_position: Callable[[int], None] = ST_Coordinate.validate
_length: Callable[[int], None] = ST_PositiveCoordinate.validate
_A = f"{{{A_NS}}}"
_P = f"{{{P_NS}}}"
EDGES = {"move": ("left", "top"), "resize": ("width", "height")}

_TRANSFORMS = {
    _P + "sp": f"{_P}spPr/{_A}xfrm",
    _P + "pic": f"{_P}spPr/{_A}xfrm",
    _P + "grpSp": f"{_P}grpSpPr/{_A}xfrm",
    _P + "graphicFrame": _P + "xfrm",
}
_LOCKS = etree.XPath("descendant-or-self::*[@noMove or @noResize or @noChangeAspect]")


def _transform(shape: Any) -> Any:
    path = _TRANSFORMS.get(shape.tag)
    if not path:
        return None
    frames = shape.findall(path)
    return frames[0] if len(frames) == 1 else None


def _locks(shape: Any) -> set[str]:
    return {
        name
        for node in _LOCKS(shape)
        for name in ("noMove", "noResize", "noChangeAspect")
        if node.get(name) in ("true", "1")
    }


def actions(shape: Any) -> list[str]:
    frame = _transform(shape)
    if frame is None:
        return []
    table = False
    if shape.tag == _P + "graphicFrame":
        # A table's size also depends on its row heights and column widths.
        table = bool(shape.xpath("./a:graphic/a:graphicData/a:tbl"))
        if not table and not shape.xpath("./a:graphic/a:graphicData/c:chart"):
            return []
    try:
        (offset,) = frame.findall(_A + "off")
        (extent,) = frame.findall(_A + "ext")
        for key in ("x", "y"):
            _position(int(offset.attrib[key]))
        for key in ("cx", "cy"):
            if int(extent.attrib[key]) <= 0:
                return []
            _length(int(extent.attrib[key]))
    except (KeyError, ValueError):
        return []
    allowed = []
    locked = _locks(shape)
    if "noMove" not in locked:
        allowed.append("move")
    if "noResize" not in locked and not table:
        allowed.append("resize")
    return allowed


def apply(shape: Any, action: str, value: str) -> None:
    pair = json.loads(value)
    keys = EDGES[action]
    if (
        not isinstance(pair, dict)
        or set(pair) != set(keys)
        or any(type(v) is not int for v in pair.values())
        or action not in actions(shape)
    ):
        raise ValueError("Expected two integer frame coordinates in EMU")
    first, second = (pair[k] for k in keys)
    frame = _transform(shape)
    if action == "move":
        _position(first)
        _position(second)
        node = frame.find(_A + "off")
        node.set("x", str(first))
        node.set("y", str(second))
        return
    _length(first)
    _length(second)
    if min(first, second) <= 0:
        raise ValueError("A shape needs positive dimensions")
    node = frame.find(_A + "ext")
    if "noChangeAspect" in _locks(shape):
        width, height = int(node.get("cx")), int(node.get("cy"))
        # The shorter edge can differ by at most half an EMU after rounding.
        if 2 * abs(first * height - second * width) > max(width, height):
            raise ValueError("This object has a locked aspect ratio")
    node.set("cx", str(first))
    node.set("cy", str(second))
