"""Bring the points a chart keeps up to date in the chart's own XML.

Everything else in the part, such as a hidden label or the format of its numbers, stays as the
file had it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

from coscribe_xlsx.parts import NAMESPACE

from .affected import Area, Cell, Reached, References, Unsupported

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_CACHES = {_C + "numRef": "numCache", _C + "strRef": "strCache"}


def refresh(
    root: Any, references: References, changed: Reached, node_of: Callable[[Cell], Any]
) -> bool:
    """Give the ranges with a `changed` cell their new points. Whether there was such a range."""
    stale = [
        node
        for node in root.iter("{*}f", "{*}sqref")
        if node.text and shows(node.text, references, changed)
    ]
    for node in stale:
        _fill(node, references, changed, node_of)
    return bool(stale)


def shows(formula: str, references: References, changed: Reached, sheet: str = "") -> bool:
    """`sheet` is where an address without a sheet name points, as a control has it."""
    reads = references.read(formula.lstrip("="), (sheet, 1, 1) if sheet else None)
    return reads.unknown or any(changed.touch(*area) for area in reads.areas)


def _fill(
    formula: Any, references: References, changed: Reached, node_of: Callable[[Cell], Any]
) -> None:
    from lxml import etree

    holder = formula.getparent()
    reads = references.read(formula.text)
    kind = _CACHES.get(holder.tag, "")
    cache = holder.find(_C + kind) if kind else None
    if cache is None or reads.unknown or len(reads.areas) != 1:
        raise Unsupported("a chart whose saved points cannot be matched to cells")
    ((sheet, area),) = reads.areas
    cells = list(_line(sheet, area))
    count = cache.find(_C + "ptCount")
    if count is None or count.get("val") != str(len(cells)):
        raise Unsupported("a chart whose saved points cannot be matched to cells")
    points = {point.get("idx"): point for point in cache.findall(_C + "pt")}
    for index, cell in enumerate(cells):
        if cell not in changed.cells:
            continue
        node = node_of(cell)
        text = None if node is None else _point(node, number=kind == "numCache")
        if text is None and holder.getparent().tag == _C + "cat" and node is not None and len(node):
            raise Unsupported("a chart label that is not the kind the chart keeps")
        point = points.pop(str(index), None)
        if text is None:
            if point is not None:
                cache.remove(point)
            continue
        if point is None:
            point = etree.Element(_C + "pt", idx=str(index))
            etree.SubElement(point, _C + "v")
            before = [p for p in cache.findall(_C + "pt") if int(p.get("idx")) < index]
            (before[-1] if before else count).addnext(point)
        point.find(_C + "v").text = text


def _line(sheet: str, area: Area) -> Iterator[Cell]:
    left, top, right, bottom = area
    if (left != right and top != bottom) or (right - left + bottom - top) > 100_000:
        raise Unsupported("a chart over a block of cells")
    for row in range(top, bottom + 1):
        for column in range(left, right + 1):
            yield sheet, row, column


def _point(node: Any, *, number: bool) -> str | None:
    """What a chart stores for a cell: a gap where a number axis gets no number."""
    kind = node.get("t", "n")
    value: str | None = node.findtext(NAMESPACE + "v")
    if number:
        return value if kind == "n" else None
    if kind == "inlineStr":
        return "".join(node.itertext(NAMESPACE + "t")) or None
    if kind == "str" or value is None:
        return value or None
    # A label shows a number in the format of its cell.
    raise Unsupported("a chart label that is not text")
