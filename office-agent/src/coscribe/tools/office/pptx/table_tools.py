"""Single and batch table cell edits share one verified save per call."""

from __future__ import annotations

import copy
import json
from typing import Any

from coscribe_pptx._ooxml_validate import assert_ooxml_valid
from coscribe_pptx.xmlns import A_NS

from ..._file_locks import locked_by_path
from . import slide_builders as sb
from . import toolkit_helpers as th
from .edit_commit import DeckEdit
from .toolkit_base import ToolkitBase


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


def replace_cell_text(cell: Any, text: str) -> None:
    """Replaces the cell's text and keeps how it looked: the new runs take the first existing
    run's font (size, colour, bold, face), which python-pptx's clear() would otherwise drop,
    leaving the table style's defaults. `**bold**` / `*italic*` markup still applies on top."""
    # The first run's own properties, if it has any: not the first run that has some, which would
    # give a plain "Revenue " the bold of a later "2026".
    run = cell.text_frame._txBody.find(f".//{{{A_NS}}}r")
    first = run.find(f"{{{A_NS}}}rPr") if run is not None else None
    look = copy.deepcopy(first) if first is not None else None
    cell.text_frame.clear()
    paragraph = cell.text_frame.paragraphs[0]
    sb.add_inline_runs(paragraph, text)
    if look is None:
        return
    for run in paragraph.runs:
        bold, italic = run.font.bold, run.font.italic
        r = run._r
        old = r.find(f"{{{A_NS}}}rPr")
        if old is not None:
            r.remove(old)
        r.insert(0, copy.deepcopy(look))
        if bold:
            run.font.bold = True
        if italic:
            run.font.italic = True


def _planned_edits(edits: str, table: Any) -> list[tuple[int, int, str]]:
    try:
        entries = json.loads(edits)
    except json.JSONDecodeError as exc:
        raise ValueError(f"EditTableCells: edits is not valid JSON: {exc}") from exc
    if not isinstance(entries, list) or not entries:
        raise ValueError(
            "EditTableCells: edits must be a non-empty JSON array of "
            '{"row": ..., "col": ..., "text": ...} objects.'
        )
    planned: list[tuple[int, int, str]] = []
    seen: set[tuple[int, int]] = set()
    for position, entry in enumerate(entries):
        row = entry.get("row") if isinstance(entry, dict) else None
        col = entry.get("col") if isinstance(entry, dict) else None
        text = entry.get("text") if isinstance(entry, dict) else None
        if (
            not isinstance(row, int)
            or isinstance(row, bool)
            or not isinstance(col, int)
            or isinstance(col, bool)
            or not isinstance(text, str)
        ):
            raise ValueError(
                f"EditTableCells: edits[{position}] must be an object with an integer "
                "row, an integer col and a string text."
            )
        table_cell(table, row, col)
        if (row, col) in seen:
            raise ValueError(
                f"EditTableCells: cell (row={row}, col={col}) named twice in one call."
            )
        seen.add((row, col))
        planned.append((row, col, text))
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
        edit.scope.cell(slide, shape.shape_id, row, col)
        replace_cell_text(table_cell(shape.table, row, col), text)
        assert_ooxml_valid(target_slide.element, "EditTableCell")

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
        a single save. `edits` is a JSON array of {"row", "col", "text"}
        objects; every entry is validated before the first cell is written,
        so one bad entry leaves the file untouched. Each cell keeps its font."""
        self._check_readable(path)
        edit = DeckEdit(self._scope, path)
        target_slide = self._slide_in(edit.prs, slide)
        shape = th.get_table_shape(target_slide, slide, shape_index)
        table = shape.table
        planned = _planned_edits(edits, table)
        for row, col, text in planned:
            edit.scope.cell(slide, shape.shape_id, row, col)
            replace_cell_text(table.cell(row, col), text)
        assert_ooxml_valid(target_slide.element, "EditTableCells")
        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(edit.files.target),
            "slide": slide,
            "shape_index": shape_index,
            "edited": len(planned),
            "cells": [{"row": row, "col": col, "text": text} for row, col, text in planned],
        }
