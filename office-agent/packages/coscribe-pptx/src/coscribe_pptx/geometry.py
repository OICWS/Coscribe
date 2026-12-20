"""PowerPoint shape frames in slide EMUs, before rotation and flips."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .xmlns import A_NS, P_NS

if TYPE_CHECKING:
    from .verification import EditScope

_A = "{" + A_NS + "}"
_P = "{" + P_NS + "}"


@dataclass(frozen=True)
class Bounds:
    """Absolute slide coordinates. Omit any field to preserve it."""

    left: int | None = None
    top: int | None = None
    width: int | None = None
    height: int | None = None

    def __post_init__(self) -> None:
        if all(value is None for value in vars(self).values()):
            raise ValueError("Specify a position or size")
        for field, value in vars(self).items():
            if value is None:
                continue
            if type(value) is not int:
                raise ValueError("Expected integer EMUs")
            if field in ("width", "height") and value <= 0:
                raise ValueError("Expected positive dimensions")


def inspected_bounds(shape: Any) -> Bounds | None:
    """The copy editor exposes only plain shapes with their own explicit frame."""
    if shape.is_placeholder or not shape._element.tag.endswith("}sp"):
        return None
    if shape._element.xpath(
        ".//*[@noMove='1' or @noMove='true' or @noResize='1' or @noResize='true'"
        " or @noChangeAspect='1' or @noChangeAspect='true']"
    ):
        return None
    if not shape._element.xpath("./p:spPr/a:xfrm[a:off[@x and @y] and a:ext[@cx and @cy]]"):
        return None
    box = slide_box(shape)
    return Bounds(*box) if min(box[2:]) > 0 else None


def apply_bounds(shape: Any, scope: EditScope, number: int, bounds: Bounds) -> None:
    """Declare the precise fields before changing the private candidate."""
    for field, value in vars(bounds).items():
        if value is not None:
            scope.request(number, shape.shape_id, field)
    _set_slide_box(shape, bounds.left, bounds.top, bounds.width, bounds.height)


def slide_box(shape: Any) -> tuple[int, int, int, int]:
    """The shape's left, top, width and height on the slide, in EMU."""
    left, top = shape.left or 0, shape.top or 0
    width, height = shape.width or 0, shape.height or 0
    for group in _groups_around(shape):
        (off_x, off_y), (scale_x, scale_y), (ch_x, ch_y) = _transform(group)
        left, top = off_x + (left - ch_x) * scale_x, off_y + (top - ch_y) * scale_y
        width, height = width * scale_x, height * scale_y
    return round(left), round(top), round(width), round(height)


def _set_slide_box(
    shape: Any,
    left: float | None = None,
    top: float | None = None,
    width: float | None = None,
    height: float | None = None,
) -> None:
    """Move or resize the shape to a slide position given in EMU; None keeps that value."""
    for group in reversed(_groups_around(shape)):
        (off_x, off_y), (scale_x, scale_y), (ch_x, ch_y) = _transform(group)
        left = None if left is None else ch_x + (left - off_x) / scale_x
        top = None if top is None else ch_y + (top - off_y) / scale_y
        width = None if width is None else width / scale_x
        height = None if height is None else height / scale_y
    if left is not None:
        shape.left = round(left)
    if top is not None:
        shape.top = round(top)
    if width is not None:
        shape.width = round(width)
    if height is not None:
        shape.height = round(height)


def _groups_around(shape: Any) -> list[Any]:
    """The `<p:grpSp>` elements holding the shape, innermost first."""
    groups = []
    parent = shape.element.getparent()
    while parent is not None and parent.tag == f"{_P}grpSp":
        groups.append(parent)
        parent = parent.getparent()
    return groups


def _transform(group: Any) -> tuple[tuple[int, int], tuple[float, float], tuple[int, int]]:
    xfrm = group.find(f"{_P}grpSpPr/{_A}xfrm")
    if xfrm is None:
        return (0, 0), (1.0, 1.0), (0, 0)

    def pair(tag: str, x: str, y: str, default: int) -> tuple[int, int]:
        node = xfrm.find(f"{_A}{tag}")
        if node is None:
            return default, default
        return int(node.get(x, default)), int(node.get(y, default))

    off, ext = pair("off", "x", "y", 0), pair("ext", "cx", "cy", 0)
    ch_off, ch_ext = pair("chOff", "x", "y", 0), pair("chExt", "cx", "cy", 0)
    scale = tuple(e / c if c else 1.0 for e, c in zip(ext, ch_ext, strict=True))
    return off, (scale[0], scale[1]), ch_off
