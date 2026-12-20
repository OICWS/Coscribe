"""Shapes on a slide addressed through groups: by index, by path (`"3/1"`, the second shape of
the group at index 3) or by name (a deck built from pages names its groups after the page's
`id`s).

A shape inside a group stores its position in the group's own child coordinates, which a group
can scale (`chOff`/`chExt` against `off`/`ext`); the tools speak slide inches, so positions go
through every enclosing group's transform both ways.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any

from coscribe_pptx.geometry import slide_box

# An index, a path through groups, or a shape's name.
ShapeRef = int | str
PATH = re.compile(r"\d+(/\d+)*")
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_EMU_PER_INCH = 914400


def walk(shapes: Any, prefix: str = "") -> Iterator[tuple[str, Any]]:
    """Every shape on the slide, groups' members included, with its path."""
    for index, shape in enumerate(shapes):
        path = f"{prefix}{index}"
        yield path, shape
        if _is_group(shape):
            yield from walk(shape.shapes, f"{path}/")


def find_shape(slide: Any, slide_number: int, ref: ShapeRef) -> Any:
    """The shape `ref` names: an index or a path, or a name used by one shape only."""
    text = str(ref).strip()
    if PATH.fullmatch(text):
        shapes, shape = slide.shapes, None
        for step in text.split("/"):
            members = list(shapes) if shapes is not None else []
            if not 0 <= int(step) < len(members):
                raise ValueError(
                    f"shape_index {text!r} out of range: slide {slide_number} has "
                    f"{len(members)} shape(s) at that level -- call ListShapes first."
                )
            shape = members[int(step)]
            shapes = shape.shapes if _is_group(shape) else None
        return shape
    named = [(path, shape) for path, shape in walk(slide.shapes) if shape.name == text]
    if len(named) == 1:
        return named[0][1]
    if not named:
        raise ValueError(
            f"No shape named {text!r} on slide {slide_number} -- call ListShapes for "
            f"the names and paths."
        )
    paths = ", ".join(path for path, _ in named)
    raise ValueError(
        f"{len(named)} shapes are named {text!r} on slide {slide_number} (paths {paths}); "
        f"give the path instead."
    )


def describe_members(
    group: Any, path: str, describe: Callable[[int, Any], dict[str, object]]
) -> list[dict[str, object]]:
    """`ListShapes`' entries for a group's members, by path, placed on the slide."""
    members = []
    for index, shape in enumerate(group.shapes):
        info = describe(index, shape)
        del info["index"]
        member_path = f"{path}/{index}"
        left, top, width, height = slide_box(shape)
        info.update(
            left_in=round(left / _EMU_PER_INCH, 2),
            top_in=round(top / _EMU_PER_INCH, 2),
            width_in=round(width / _EMU_PER_INCH, 2),
            height_in=round(height / _EMU_PER_INCH, 2),
        )
        if _is_group(shape):
            info["members"] = describe_members(shape, member_path, describe)
        members.append({"path": member_path, **info})
    return members


def in_group(shape: Any) -> bool:
    return bool(shape.element.getparent().tag == f"{_P}grpSp")


def _is_group(shape: Any) -> bool:
    return bool(shape.element.tag == f"{_P}grpSp")
