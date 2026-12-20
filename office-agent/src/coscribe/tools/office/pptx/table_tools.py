"""Single and batch table cell edits share one verified save per call."""

from __future__ import annotations

import json
from typing import Any

from coscribe_ooxml import assert_ooxml_valid
from coscribe_pptx import EditOperation
from coscribe_pptx.cells import apply_cell_edits

from ..._file_locks import locked_by_path
from ..markdown_blocks import parse_inline_runs
from . import toolkit_helpers as th
from .edit_commit import DeckEdit
from .toolkit_base import ToolkitBase


def _planned_edits(edits: str) -> list[tuple[int, int, str]]:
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
        planned.append((row, col, text))
    return planned


def _apply(edit: DeckEdit, slide: Any, shape: Any, cells: list[tuple[int, int, str]]) -> None:
    operations = [
        EditOperation(slide.slide_id, "cell", shape.shape_id, text, row=row, col=col)
        for row, col, text in cells
    ]
    apply_cell_edits(slide, edit.scope, operations, parse_inline_runs)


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
        _apply(edit, target_slide, shape, [(row, col, text)])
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
        planned = _planned_edits(edits)
        _apply(edit, target_slide, shape, planned)
        assert_ooxml_valid(target_slide.element, "EditTableCells")
        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(edit.files.target),
            "slide": slide,
            "shape_index": shape_index,
            "edited": len(planned),
            "cells": [{"row": row, "col": col, "text": text} for row, col, text in planned],
        }
