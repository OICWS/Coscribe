"""Native table edits on a private candidate. The caller verifies and publishes it."""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterator, Sequence
from typing import TYPE_CHECKING, Any

from .xmlns import A_NS

if TYPE_CHECKING:
    from .editing import EditOperation
    from .verification import EditScope

Runs = Sequence[tuple[str, bool, bool]]


def _literal(text: str) -> Runs:
    return [(text, False, False)] if text else []


def editable_table(shape: Any) -> bool:
    return bool(
        shape.has_table
        and not shape._element.xpath(
            ".//*[@noSelect='1' or @noSelect='true' or @noTextEdit='1' or @noTextEdit='true']"
        )
    )


def table_cell(table: Any, row: int, col: int) -> Any:
    """The cell at 0-based (row, col), refused when it is out of range or hidden under a merge:
    text written there would not show, while the result would say it was written."""
    n_rows, n_cols = len(table.rows), len(table.columns)
    if not 0 <= row < n_rows or not 0 <= col < n_cols:
        raise ValueError(
            f"cell (row={row}, col={col}) out of range: table has {n_rows} row(s) "
            f"x {n_cols} column(s)."
        )
    cell = table.cell(row, col)
    if cell.is_spanned:
        raise ValueError(
            f"cell (row={row}, col={col}) is covered by a merged cell; edit the merged "
            "cell's top-left cell instead."
        )
    return cell


def replace_cell_text(cell: Any, runs: Runs) -> None:
    """Inherit only the first run's properties, then apply explicit inline emphasis."""
    first = cell.text_frame._txBody.find(f".//{{{A_NS}}}r")
    look = first.find(f"{{{A_NS}}}rPr") if first is not None else None
    cell.text_frame.clear()
    paragraph = cell.text_frame.paragraphs[0]
    for text, bold, italic in runs:
        run = paragraph.add_run()
        run.text = text
        if look is not None:
            run._r.insert(0, copy.deepcopy(look))
        if bold:
            run.font.bold = True
        if italic:
            run.font.italic = True


def _members(shapes: Any) -> Iterator[Any]:
    for shape in shapes:
        yield shape
        if shape._element.tag.endswith("}grpSp"):
            yield from _members(shape.shapes)


def _resolve_table(slide: Any, shape_id: int) -> Any:
    ids = slide._element.xpath(".//p:cNvPr/@id")
    if type(shape_id) is not int or sum(int(i) == shape_id for i in ids) != 1:
        raise ValueError("Missing or ambiguous table ID")
    shape = next((s for s in _members(slide.shapes) if s.shape_id == shape_id), None)
    if shape is None or not editable_table(shape):
        raise ValueError("Expected an unlocked table")
    return shape.table


def apply_cell_edits(
    slide: Any,
    scope: EditScope,
    operations: Sequence[EditOperation],
    split_text: Callable[[str], Runs] = _literal,
) -> None:
    """Bind a single table batch to its original cells before writing any text."""
    if not operations or operations[0].shape_id is None:
        raise ValueError("Expected a table ID")
    target = operations[0].shape_id
    table = _resolve_table(slide, target)
    number = scope.slides[str(slide.part.partname).lstrip("/")]
    planned: dict[tuple[int, int], tuple[Any, Runs]] = {}
    for op in operations:
        if op.action != "cell" or op.slide_id != slide.slide_id or op.shape_id != target:
            raise ValueError("Expected operations for the same slide and table")
        row, col = op.row, op.col
        if type(row) is not int or type(col) is not int:
            raise ValueError("Expected integer row and column")
        if (row, col) in planned:
            raise ValueError(
                f"EditTableCells: cell (row={row}, col={col}) named twice in one call."
            )
        cell = table_cell(table, row, col)
        planned[row, col] = (cell, split_text(op.value))
    for row, col in planned:
        scope.cell(number, target, row, col)
    for cell, runs in planned.values():
        replace_cell_text(cell, runs)
