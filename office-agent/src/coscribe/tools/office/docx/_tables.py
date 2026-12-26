"""Joining a table that a document shows in two pieces (two tables back to back, or one floating
beside a picture) into one, its columns lined up on one grid."""

from __future__ import annotations

from typing import Any

from coscribe_docx import shown_text

from ..._native_docx_tracks.tracks import _norm

# Column edges closer than this (in twentieths of a point) are one edge: two halves of a split
# table rarely end at exactly the same width.
_SNAP = 40


def _w(name: str) -> str:
    from docx.oxml.ns import qn

    return str(qn(f"w:{name}"))


def _text(element: Any) -> str:
    return "".join(t.text or "" for t in element.iter(_w("t")))


def _in_a_cell(table: Any, wanted: str) -> bool:
    return any(_norm(wanted)[0] in _norm(shown_text(cell))[0] for cell in table.iter(_w("tc")))


def _empty_part(element: Any) -> bool:
    """Only formatting and blank text: bookmark endpoints are content, even on a blank line."""
    tag = element.tag
    if tag == _w("t"):
        return not (element.text or "").strip()
    if tag == _w("pPr"):
        return element.find(_w("sectPr")) is None
    if tag == _w("r"):
        return all(_empty_part(child) for child in element)
    return tag in (_w("rPr"), _w("proofErr"))


def is_blank(element: Any) -> bool:
    """An empty paragraph between two tables, safe to drop when joining their rows."""
    return element.tag == _w("p") and all(_empty_part(child) for child in element)


def _own_rows(table: Any) -> list[Any]:
    """The table's rows, wrapped or not, leaving out the rows of tables nested in its cells."""
    return [row for row in table.iter(_w("tr")) if _holder(row) is table]


def _holder(element: Any) -> Any:
    holder = element.getparent()
    while holder is not None and holder.tag != _w("tbl"):
        holder = holder.getparent()
    return holder


def _wrapped(table: Any) -> bool:
    rows = _own_rows(table)
    cells = [cell for row in rows for cell in row.iter(_w("tc")) if _holder(cell) is table]
    return any(row.getparent() is not table for row in rows) or any(
        cell.getparent().tag != _w("tr") for cell in cells
    )


def tables_in_two_pieces(document: Any) -> list[str]:
    """The start of each top-level table that follows another with only empty paragraphs
    between: two such tables usually show as one table split in two."""
    found = []
    for table in document.element.body.iterchildren(_w("tbl")):
        before = table.getprevious()
        while before is not None and is_blank(before):
            before = before.getprevious()
        if before is not None and before.tag == _w("tbl"):
            cells = " ".join(_text(cell).strip() for cell in table.iter(_w("tc")))
            found.append(" ".join(cells.split())[:40])
    return found


def _grid(table: Any) -> list[int]:
    grid = table.find(_w("tblGrid"))
    if grid is None:
        return []
    return [int(col.get(_w("w"), "0")) for col in grid.iterchildren(_w("gridCol"))]


def _edges(widths: list[int]) -> list[int]:
    edges, total = [0], 0
    for width in widths:
        total += width
        edges.append(total)
    return edges


def _int_val(parent: Any, name: str) -> int:
    child = parent.find(_w(name)) if parent is not None else None
    return int(child.get(_w("val"), "1")) if child is not None else 0


def _set_val(parent: Any, name: str, value: int, after: tuple[str, ...] = ()) -> None:
    """`<w:name w:val=value>` in `parent`, placed after its `after` siblings as the schema
    orders them, or none when `value` says the default (1 for gridSpan, 0 otherwise)."""
    from lxml import etree

    child = parent.find(_w(name))
    if value == (1 if name == "gridSpan" else 0):
        if child is not None:
            parent.remove(child)
        return
    if child is None:
        child = etree.Element(_w(name))
        earlier = [c for c in parent if c.tag in {_w(a) for a in after}]
        if earlier:
            earlier[-1].addnext(child)
        else:
            parent.insert(0, child)
    child.set(_w("val"), str(value))


def _row_spans(row: Any, edges: list[int]) -> tuple[list[tuple[int, int]], int, int]:
    """Each cell's left and right edge on the table's own grid, and the row's empty columns
    before and after."""
    properties = row.find(_w("trPr"))
    before, after = _int_val(properties, "gridBefore"), _int_val(properties, "gridAfter")
    column, spans = before, []
    for cell in row.iterchildren(_w("tc")):
        span = max(1, _int_val(cell.find(_w("tcPr")), "gridSpan"))
        last = min(column + span, len(edges) - 1)
        spans.append((edges[column], edges[last]))
        column += span
    return spans, edges[before], edges[min(column + after, len(edges) - 1)]


def _snapped(edge: int, onto: list[int]) -> int:
    near = min(onto, key=lambda kept: abs(kept - edge))
    return near if abs(near - edge) <= _SNAP else edge


def _regrid(row: Any, spans: list[tuple[int, int]], start: int, union: list[int]) -> None:
    from lxml import etree

    def index(edge: int) -> int:
        return union.index(_snapped(edge, union))

    properties = row.find(_w("trPr"))
    first = index(spans[0][0]) if spans else index(start)
    if first or (properties is not None and properties.find(_w("gridBefore")) is not None):
        if properties is None:
            properties = etree.Element(_w("trPr"))
            row.insert(0 if row[0].tag != _w("tblPrEx") else 1, properties)
        _set_val(properties, "gridBefore", first, ("cnfStyle", "divId"))
    for cell, (left, right) in zip(row.iterchildren(_w("tc")), spans, strict=True):
        cell_properties = cell.find(_w("tcPr"))
        if cell_properties is None:
            cell_properties = etree.Element(_w("tcPr"))
            cell.insert(0, cell_properties)
        _set_val(cell_properties, "gridSpan", index(right) - index(left), ("cnfStyle", "tcW"))
    if properties is not None and properties.find(_w("gridAfter")) is not None:
        last = index(spans[-1][1]) if spans else first
        after = ("cnfStyle", "divId", "gridBefore")
        _set_val(properties, "gridAfter", len(union) - 1 - last, after)


def _move_rows(source: Any, target: Any) -> int:
    """Moves the rows and what sits between them (bookmark and comment marks) in their order;
    the table's own properties and grid stay behind."""
    moved = [c for c in source if c.tag not in (_w("tblPr"), _w("tblGrid"))]
    target.extend(moved)
    return sum(1 for child in moved if child.tag == _w("tr"))


def join_tables(document: Any, text: str, what: str) -> str:
    """Joins the one table holding `text` with the table right after it (empty paragraphs
    between are dropped); the joined table keeps the first one's properties, and every row's
    cells keep their edges on a grid that has the columns of both."""
    from lxml import etree

    wanted = text.strip()
    if not wanted:
        raise ValueError(f"{what}: table is empty")
    body = document.element.body
    tables = [t for t in body.iterchildren(_w("tbl")) if _in_a_cell(t, wanted)]
    if not tables:
        raise ValueError(f"{what}: no table holds {text!r}")
    if len(tables) > 1:
        raise ValueError(f"{what}: {len(tables)} tables hold {text!r}; give text only one holds")
    first = tables[0]
    between, second = [], first.getnext()
    while second is not None and is_blank(second):
        between.append(second)
        second = second.getnext()
    if second is not None and second.tag == _w("p"):
        if next(second.iter(_w("bookmarkStart"), _w("bookmarkEnd")), None) is not None:
            raise ValueError(f"{what}: joining across this paragraph would delete a bookmark")
    if second is None or second.tag != _w("tbl"):
        raise ValueError(
            f"{what}: the table holding {text!r} is not followed by another table (only empty "
            "paragraphs may stand between them)"
        )
    for table in (first, second):
        if _wrapped(table):
            raise ValueError(
                f"{what}: a table has rows or cells inside a content control or other wrapper, "
                "which join_tables does not move; nothing was changed"
            )
    first_edges, second_edges = _edges(_grid(first)), _edges(_grid(second))
    union = sorted({*first_edges, *(_snapped(e, first_edges) for e in second_edges)})
    rows = [(row, first_edges) for row in first.iterchildren(_w("tr"))] + [
        (row, second_edges) for row in second.iterchildren(_w("tr"))
    ]
    placed = [(row, *_row_spans(row, edges)) for row, edges in rows]
    if any(
        _snapped(left, union) == _snapped(right, union)
        for _, spans, _, _ in placed
        for left, right in spans
    ):
        raise ValueError(
            f"{what}: a column of one table is narrower than {_SNAP} twips beside an edge of the "
            "other, so lining them up would leave a cell no width; nothing was changed"
        )
    for row, spans, start, _ in placed:
        _regrid(row, spans, start, union)
    grid = first.find(_w("tblGrid"))
    for column in list(grid):
        grid.remove(column)
    for left, right in zip(union, union[1:], strict=False):
        etree.SubElement(grid, _w("gridCol")).set(_w("w"), str(right - left))
    added = _move_rows(second, first)
    for element in [*between, second]:
        body.remove(element)
    total = len(list(first.iterchildren(_w("tr"))))
    return f"{what}: joined {added} row(s) onto the table, which now has {total} rows"
