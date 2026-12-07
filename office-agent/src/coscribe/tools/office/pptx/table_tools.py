"""Batch table cell edits: one call and one save for many cells.

Its own mixin because shape_tools.py sits at the ratchet's per-file line
budget; the single-cell edit and the merge stay with the other shape tools.
"""

from __future__ import annotations

from ..._file_locks import locked_by_path
from . import slide_builders as sb
from . import toolkit_helpers as th
from .toolkit_base import ToolkitBase


class TableToolsMixin(ToolkitBase):
    @locked_by_path
    def edit_pptx_table_cells(
        self, path: str, slide: int, shape_index: int | str, edits: str
    ) -> dict[str, object]:
        """Replace several cells of one existing table in a single call and
        a single save. `edits` is a JSON array of {"row", "col", "text"}
        objects; every entry is validated before the first cell is written,
        so one bad entry leaves the file untouched."""
        import json

        try:
            entries = json.loads(edits)
        except json.JSONDecodeError as exc:
            raise ValueError(f"EditTableCells: edits is not valid JSON: {exc}") from exc
        if not isinstance(entries, list) or not entries:
            raise ValueError(
                "EditTableCells: edits must be a non-empty JSON array of "
                '{"row": ..., "col": ..., "text": ...} objects.'
            )
        prs, file_path, target_slide = self._open_slide(path, slide)
        shape = th.get_table_shape(target_slide, slide, shape_index)
        table = shape.table
        n_rows, n_cols = len(table.rows), len(table.columns)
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
            if not 0 <= row < n_rows or not 0 <= col < n_cols:
                raise ValueError(
                    f"cell (row={row}, col={col}) out of range: table has {n_rows} row(s) "
                    f"x {n_cols} column(s) -- call ListShapes first to confirm "
                    f"table_dimensions."
                )
            if (row, col) in seen:
                raise ValueError(
                    f"EditTableCells: cell (row={row}, col={col}) named twice in one call."
                )
            seen.add((row, col))
            planned.append((row, col, text))
        for row, col, text in planned:
            cell = table.cell(row, col)
            # .clear() first -- same replace-not-append reasoning as edit_pptx_table_cell.
            cell.text_frame.clear()
            sb.add_inline_runs(cell.text_frame.paragraphs[0], text)
        prs.save(str(file_path))

        return {
            "path": self._scope.relative(file_path),
            "slide": slide,
            "shape_index": shape_index,
            "edited": len(planned),
            "cells": [{"row": row, "col": col, "text": text} for row, col, text in planned],
        }
