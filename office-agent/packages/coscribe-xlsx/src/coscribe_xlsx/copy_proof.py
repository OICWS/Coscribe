"""Prove the exact input values, formula results and chart points in the saved package."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from .affected import Cell, address
from .calculation_proof import Calculation, region
from .compare import Fields
from .inspection import input_at, same_value, stored_number
from .opening import stored_text
from .package import EditRefused, Source, xml
from .parts import NAMESPACE as S
from .parts import located_cells
from .reading import Value
from .shared_xml import shared_elements

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _canonical(root: Any) -> bytes:
    from lxml import etree

    return bytes(etree.tostring(root.getroottree(), method="c14n", with_comments=True))


def _one(parent: Any, tag: str) -> Any:
    nodes = parent.findall(tag)
    if len(nodes) != 1:
        raise EditRefused("Missing or ambiguous value or cache in the Excel copy.")
    return nodes[0]


def _matches_number(text: str | None, expected: Any) -> bool:
    if type(expected) not in (int, float, Decimal):
        return False
    try:
        return stored_number(text) == Decimal(str(expected))
    except EditRefused:
        return False


def _input(node: Any, value: Value) -> bool:
    kind = node.get("t", "n")
    if value is None:
        return kind == "n" and len(node) == 0
    if len(node) != 1:
        return False
    if isinstance(value, str):
        inline = _one(node, S + "is")
        text = _one(inline, S + "t")
        return (
            kind == "inlineStr"
            and len(inline) == 1
            and not inline.attrib
            and not inline.text
            and len(text) == 0
            and text.attrib == {_SPACE: "preserve"}
            and text.text == stored_text(value)
        )
    raw = _one(node, S + "v")
    if len(raw) or raw.attrib:
        return False
    if isinstance(value, bool):
        return kind == "b" and str(raw.text) == str(int(value))
    return kind == "n" and _matches_number(raw.text, value)


def _result(node: Any, expected: Decimal) -> bool:
    cached = _one(node, S + "v")
    return (
        node.get("t", "n") == "n"
        and not cached.attrib
        and len(cached) == 0
        and _matches_number(cached.text, expected)
    )


def _worksheet(
    before: bytes, after: bytes, sheet: str, changes: set[Cell], plan: Calculation
) -> None:
    old, new = xml(before), xml(after)
    original, output = dict(located_cells(old)), dict(located_cells(new))
    for cell in changes:
        at = address(cell)
        first, last = original[at], output[at]
        if cell in plan.inputs:
            if not _input(last, plan.inputs[cell]):
                raise EditRefused(f"Wrong saved input type or value at {sheet}!{at}.")
            for node in (first, last):
                del node[:]
        else:
            # Only the numeric result may change. Keep the formula itself, even its attributes.
            for node in (first, last):
                for child in node.findall(S + "v"):
                    node.remove(child)
        for node in (first, last):
            node.attrib.pop("t", None)
    if _canonical(old) != _canonical(new):
        raise EditRefused(f"Collateral XML changes on worksheet {sheet}.")
    # Canonical XML treats an empty tag and a pair of tags as identical.
    if shared := plan.source.shared[sheet]:
        ordinary = plan.source.ordinary_members.get(sheet, set())
        expected = shared_elements(before, ordinary)
        if len(expected) != len(shared) + len(ordinary) or expected != shared_elements(
            after, ordinary
        ):
            raise EditRefused(f"Collateral change to shared formula XML on worksheet {sheet}.")


def _chart_cells(formula: Any, source: Source) -> tuple[list[Cell], dict[int, Any], bool]:
    ref = formula.getparent()
    if formula.tag != _C + "f" or ref.tag not in (_C + "numRef", _C + "strRef"):
        raise EditRefused("Unsupported chart reference or cache type.")
    numeric = ref.tag == _C + "numRef"
    cache = _one(ref, _C + ("numCache" if numeric else "strCache"))
    cells = list(region(formula.text or "", "", source))
    if cells[0][1] != cells[-1][1] and cells[0][2] != cells[-1][2]:
        raise EditRefused("A chart series must refer to a single row or column.")
    if _one(cache, _C + "ptCount").get("val") != str(len(cells)):
        raise EditRefused("The chart point count differs from its data range.")
    points = {}
    for point in cache.findall(_C + "pt"):
        index = int(point.get("idx", "-1"))
        if not 0 <= index < len(cells) or index in points:
            raise EditRefused("Duplicate or invalid chart point index.")
        points[index] = _one(point, _C + "v")
    return cells, points, numeric


def _matches(value: Any, point: Any, numeric: bool) -> bool:
    if point is None:
        return value is None
    if numeric:
        return _matches_number(point.text, value)
    return isinstance(value, str) and point.text == value


def _chart(before: bytes, after: bytes, plan: Calculation, saved: Source) -> bool:
    old, new = xml(before), xml(after)
    if (
        old.tag != _C + "chartSpace"
        or next(old.iter(_C + "externalData", _C + "pivotSource"), None) is not None
    ):
        raise EditRefused("Unsupported chart data source.")
    touched = False
    for first, last in zip(old.iter("{*}f", "{*}sqref"), new.iter("{*}f", "{*}sqref"), strict=True):
        cells, original, numeric = _chart_cells(first, plan.source)
        _, points, _ = _chart_cells(last, saved)
        for index, cell in enumerate(cells):
            point = points.get(index)
            value = plan.results.get(cell)
            if value is None:
                read = saved.workbook[cell[0]]._cells.get(cell[1:])
                value = None if read is None else read.value
                if type(value) in (int, float):
                    node = saved.cells[cell[0]][address(cell)]
                    if not _matches_number(node.findtext(S + "v"), value):
                        raise EditRefused(f"Chart source unverified at {cell[0]}!{address(cell)}.")
            if not _matches(value, point, numeric):
                raise EditRefused(f"Chart value unverified at {cell[0]}!{address(cell)}.")
            if cell in plan.affected or cell in plan.inputs:
                touched = True
                if index not in original or point is None:
                    raise EditRefused("Adding or removing chart points is unsupported.")
                original[index].text = point.text
    if _canonical(old) != _canonical(new):
        raise EditRefused("Collateral chart changes outside the checked cache points.")
    return touched


def verify_parts(plan: Calculation, saved: Source, fields: Fields) -> tuple[str, ...]:
    """Compare every member, allowing only checked value slots in affected parts."""
    source = plan.source
    if list(source.entries) != list(saved.entries) or source.parts != saved.parts:
        raise EditRefused("Workbook parts, order or worksheet identities changed.")
    by_sheet: dict[str, set[Cell]] = defaultdict(set)
    for cell, value in plan.inputs.items():
        at = address(cell)
        current = input_at(saved, fields, cell[0], at)
        if current.reason or not same_value(current.value, value):
            raise EditRefused(f"Wrong saved input at {cell[0]}!{at}.")
        by_sheet[cell[0]].add(cell)
    for cell, expected in plan.results.items():
        at = address(cell)
        if not _result(saved.cells[cell[0]][at], expected):
            raise EditRefused(f"Missing or incorrect formula cache at {cell[0]}!{at}.")
        if cell in plan.affected:
            by_sheet[cell[0]].add(cell)
    allowed = set()
    for sheet, changes in by_sheet.items():
        part = source.parts[sheet]
        _worksheet(source.entries[part], saved.entries[part], sheet, changes, plan)
        allowed.add(part)
    for part in sorted(source.charts):
        if _chart(source.entries[part], saved.entries[part], plan, saved):
            allowed.add(part)
    changed = tuple(n for n, raw in source.entries.items() if saved.entries[n] != raw)
    if not allowed.issuperset(changed):
        raise EditRefused("Collateral changes outside the requested worksheets or charts.")
    return changed
