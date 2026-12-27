"""Single and batch table cell edits share one verified save per call."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from coscribe_pptx.appearance import set_cell_fill
from coscribe_pptx.text_edit import Line, rewrite_text
from coscribe_pptx.theme import THEME_HEX_RE

from ..._file_locks import locked_by_path
from ..._known_fields import refuse_unknown_fields
from ..markdown_blocks import parse_inline_runs
from . import toolkit_helpers as th
from .edit_commit import DeckEdit
from .toolkit_base import ToolkitBase

_FIELDS = {"row", "col", "text", "fill_color"}


def table_cell(table: Any, row: int, col: int) -> Any:
    """The cell at 0-based (row, col), refused when it is out of range or hidden under a merge:
    text written there would not show, while the result would say it was written."""
    n_rows, n_cols = len(table.rows), len(table.columns)
    if not 0 <= row < n_rows or not 0 <= col < n_cols:
        raise ValueError(
            f"cell (row={row}, col={col}) out of range: table has {n_rows} row(s) "
            f"x {n_cols} column(s) -- call ListShapes first to confirm "
            f"table_dimensions."
        )
    cell = table.cell(row, col)
    if cell.is_spanned:
        raise ValueError(
            f"cell (row={row}, col={col}) is covered by a merged cell; edit the merged "
            "cell's top-left cell instead."
        )
    return cell


def replace_cell_text(cell: Any, text: str, where: str = "This cell") -> bool:
    """The cell says `text`, with `**bold**` and `*italic*` markup applied on top of the look its
    words have. Returns whether a link or field went with a line that is no longer there."""
    lines = [Line(parse_inline_runs(line)) for line in text.split("\n")]
    return rewrite_text(cell.text_frame._txBody, lines, where)


def _write_cell(edit: DeckEdit, slide: int, shape: Any, row: int, col: int, text: str) -> None:
    edit.scope.cell(slide, shape.shape_id, row, col)
    where = f"Cell row={row}, col={col} on slide {slide}"
    if replace_cell_text(table_cell(shape.table, row, col), text, where):
        edit.scope.drops_links(slide, shape.shape_id, (row, col))


@dataclass(frozen=True)
class _CellEdit:
    row: int
    col: int
    text: str | None
    fill_color: str

    def written(self) -> dict[str, object]:
        text = {} if self.text is None else {"text": self.text}
        fill = {"fill_color": self.fill_color} if self.fill_color else {}
        return {"row": self.row, "col": self.col, **text, **fill}


def _fill_cell(edit: DeckEdit, slide: int, page: Any, shape: Any, cell: _CellEdit) -> None:
    edit.scope.cell_fill(slide, shape.shape_id, cell.row, cell.col)
    set_cell_fill(table_cell(shape.table, cell.row, cell.col), cell.fill_color, page)


def _planned_edits(edits: str, table: Any) -> list[_CellEdit]:
    try:
        entries = json.loads(edits)
    except json.JSONDecodeError as exc:
        raise ValueError(f"EditTableCells: edits is not valid JSON: {exc}") from exc
    if not isinstance(entries, list) or not entries:
        raise ValueError(
            "EditTableCells: edits must be a non-empty JSON array of "
            '{"row": ..., "col": ..., "text": ..., "fill_color": ...} objects.'
        )
    planned: list[_CellEdit] = []
    seen: set[tuple[int, int]] = set()
    for position, entry in enumerate(entries):
        row = entry.get("row") if isinstance(entry, dict) else None
        col = entry.get("col") if isinstance(entry, dict) else None
        text = entry.get("text") if isinstance(entry, dict) else None
        fill = entry.get("fill_color", "") if isinstance(entry, dict) else None
        if (
            not isinstance(row, int)
            or isinstance(row, bool)
            or not isinstance(col, int)
            or isinstance(col, bool)
            or not isinstance(fill, str)
            or not (isinstance(text, str) or (text is None and (fill or set(entry) - _FIELDS)))
        ):
            raise ValueError(
                f"EditTableCells: edits[{position}] must be an object with an integer "
                "row, an integer col and a string text, fill_color or both."
            )
        refuse_unknown_fields(entry, _FIELDS, f"EditTableCells: edits[{position}]")
        fill = fill.removeprefix("#").upper()
        if fill and not THEME_HEX_RE.match(fill):
            raise ValueError(
                f"EditTableCells: edits[{position}] fill_color {fill!r} must be a "
                "6-hex-digit color, e.g. 'FFF2CC'."
            )
        table_cell(table, row, col)
        if (row, col) in seen:
            raise ValueError(
                f"EditTableCells: cell (row={row}, col={col}) named twice in one call."
            )
        seen.add((row, col))
        planned.append(_CellEdit(row, col, text, fill))
    return planned


class TableToolsMixin(ToolkitBase):
    @locked_by_path
    def edit_pptx_table_cell(
        self, path: str, slide: int, shape_index: int | str, row: int, col: int, text: str
    ) -> dict[str, object]:
        """Replace one cell's text in an existing table, in place, on
        any already-existing .pptx -- call `ListShapes` first to
        find the table's `shape_index` and its `table_dimensions`
        (rows/cols); `row`/`col` are 0-based. Every other cell, and the
        rest of the deck, is untouched."""
        self._check_readable(path)
        edit = DeckEdit(self._scope, path)
        target_slide = self._slide_in(edit.prs, slide)
        shape = th.get_table_shape(target_slide, slide, shape_index)
        _write_cell(edit, slide, shape, row, col, text)
        edit.check_schema(target_slide.part, "EditTableCell")

        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(edit.files.target),
            "slide": slide,
            "shape_index": shape_index,
            "row": row,
            "col": col,
            "text": text,
        }

    @locked_by_path
    def edit_pptx_table_cells(
        self, path: str, slide: int, shape_index: int | str, edits: str
    ) -> dict[str, object]:
        """Replace several cells of one existing table in a single call and
        a single save. `edits` is a JSON array of {"row", "col"} objects
        with "text", "fill_color" or both; every entry is validated before the
        first cell is written, so one bad entry leaves the file untouched.
        Each cell keeps its font."""
        self._check_readable(path)
        edit = DeckEdit(self._scope, path)
        target_slide = self._slide_in(edit.prs, slide)
        shape = th.get_table_shape(target_slide, slide, shape_index)
        planned = _planned_edits(edits, shape.table)
        for cell in planned:
            if cell.text is not None:
                _write_cell(edit, slide, shape, cell.row, cell.col, cell.text)
            if cell.fill_color:
                _fill_cell(edit, slide, target_slide, shape, cell)
        edit.check_schema(target_slide.part, "EditTableCells")
        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(edit.files.target),
            "slide": slide,
            "shape_index": shape_index,
            "edited": len(planned),
            "cells": [cell.written() for cell in planned],
        }
