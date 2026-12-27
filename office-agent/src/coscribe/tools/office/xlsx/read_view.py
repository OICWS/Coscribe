"""A read-only view of one revision, not an editable workbook or a calculation."""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from coscribe_xlsx import FormulaCaches, cell_bounds, open_workbook, reading_value

from ..._output_truncation import MAX_READ_CHARS
from .chart_labels import install_chart_readers
from .guard import SPARKLINES, watch_drops
from .helpers import _render_sheet_table
from .overview import sheet_layout

# The rendered grid, not the compressed file size: sparse sheets can have huge dimensions.
_FULL_GRID = 10_000
_BODY_CHARS = MAX_READ_CHARS - 4_000


@dataclass(frozen=True)
class Sheet:
    source: Any
    rows: int
    cols: int
    dimensions: str

    @classmethod
    def of(cls, source: Any) -> Sheet:
        if not hasattr(source, "iter_rows"):
            return cls(source, 0, 0, "chart sheet")
        return cls(source, source.max_row, source.max_column, source.dimensions)

    @property
    def size(self) -> int:
        return self.rows * self.cols


class WorkbookView:
    def __init__(self, data: bytes, *, keep_vba: bool = False) -> None:
        self.caches: FormulaCaches = {}
        self.formulas = True
        self.note = ""
        install_chart_readers()
        try:
            with watch_drops() as features:
                book = open_workbook(
                    BytesIO(data), formula_caches=self.caches, keep_vba=keep_vba
                )
            dropped = sorted(features)
            if dropped:
                self.note = (
                    "\n\nDetected " + ", ".join(dropped) + ". WriteCells will save a guarded copy. "
                )
                if dropped == [SPARKLINES]:
                    self.note += (
                        "It restores self-contained sparkline groups and reports retained_in_copy. "
                    )
                self.note += "Deliver the returned copy. Leave the original in place."
        except (KeyError, ValueError, TypeError, AttributeError, OSError, zipfile.BadZipFile):
            # A values-only workbook may still open when a formula or layout cannot be decoded.
            self.caches.clear()
            self.formulas = False
            self.note = "\n\nOnly saved values could be read; formulas and layout are unavailable."
            book = open_workbook(BytesIO(data), data_only=True)
        self.sheets = {name: Sheet.of(book[name]) for name in book.sheetnames}

    def _saved(self, cell: Any, name: str) -> tuple[Any, str | None]:
        if cell.data_type == "f":
            return self.caches.get(name, {}).get((cell.row, cell.column), (None, "missing"))
        return cell.value, None

    def _table(self, name: str, sheet: Sheet) -> str | None:
        table = _render_sheet_table(
            sheet.source, lambda cell: self._saved(cell, name)[0], _BODY_CHARS
        )
        if table is None:
            return None
        layout = sheet_layout(sheet.source) if sheet.size and self.formulas else ""
        if len(table) + len(layout) > _BODY_CHARS:
            return None
        return f"{table}\n\n{layout}" if layout else table

    def _inventory(self, selected: str | None, reason: str, area: str | None = None) -> str:
        lines = ["Workbook sheets (used ranges; hidden sheets are included):"]
        length = len(lines[0])
        count = 0
        for name, sheet in self.sheets.items():
            line = f"- {name!r}: {sheet.dimensions} ({sheet.source.sheet_state})"
            if length + len(line) + 1 > _BODY_CHARS // 4:
                break
            lines.append(line)
            length += len(line) + 1
            count += 1
        if count != len(self.sheets):
            lines.append(
                f"Listed {count} of {len(self.sheets)} sheets; remaining sheet names omitted."
            )
        scope = f"{selected!r}!{area}" if area else "no worksheet cell range"
        lines.append(
            f"\n{reason} Returned {scope}; other cells, sheet layout and objects are omitted."
        )
        lines.append(
            "Read with sheet and cell_range (A1:B20, up to 1,000 cells); "
            "split large ranges into smaller ones."
        )
        return "\n".join(lines)

    def _range(self, name: str, area: str) -> str:
        left, top, right, bottom = cell_bounds(area)
        from openpyxl.utils.cell import get_column_letter

        sheet = self.sheets[name]
        if not sheet.size:
            raise ValueError(f"{name!r} is a chart sheet, not a worksheet.")
        text = self._inventory(name, "Requested rectangle only.", area)
        lines = [text, "", "One JSON record per cell (saved formula results are not recalculated):"]
        size = sum(map(len, lines))
        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                cell = sheet.source._cells.get((row, col))
                item: dict[str, Any] = {"cell": f"{get_column_letter(col)}{row}"}
                # Full-sheet iteration may materialize empty default cells in this view.
                # Keep their range records identical to absent cells, but preserve styles
                # and cells with text (including empty strings) or formulas.
                if cell is None or (
                    cell.value is None and cell.data_type == "n" and not cell.has_style
                ):
                    item["value"] = None
                else:
                    saved, status = self._saved(cell, name)
                    item["number_format"] = cell.number_format
                    if status is None:
                        item["value"] = reading_value(saved)
                    else:
                        formula = getattr(cell.value, "text", cell.value)
                        if not isinstance(formula, str):
                            raise ValueError("This range contains an unsupported formula type.")
                        item.update(
                            formula=formula, cached_value=reading_value(saved), cache_status=status
                        )
                line = json.dumps(item, ensure_ascii=False)
                size += len(line) + 1
                if size > _BODY_CHARS:
                    raise ValueError(
                        "The requested range contains too much text. Read a smaller cell_range."
                    )
                lines.append(line)
        return "\n".join(lines)

    def read(self, sheet: str | None, area: str | None) -> str:
        if sheet is not None and sheet not in self.sheets:
            raise ValueError(f"Sheet {sheet!r} not found. Available sheets: {list(self.sheets)}")
        if area:
            if sheet is None:
                raise ValueError("Specify sheet with cell_range.")
            return self._range(sheet, area) + self.note
        selected = [sheet] if sheet else list(self.sheets)
        if sum(self.sheets[name].size for name in selected) > _FULL_GRID:
            return (
                self._inventory(sheet, "Workbook or requested sheet is too large for a full read.")
                + self.note
            )
        sections: list[str] = []
        size = 0
        for name in selected:
            table = self._table(name, self.sheets[name])
            if table is None:
                break
            section = table if sheet else f"## {name}\n\n{table}"
            size += len(section) + 2
            if size > _BODY_CHARS:
                break
            sections.append(section)
        else:
            return "\n\n".join(sections) + self.note
        return (
            self._inventory(sheet, "Cell text or layout exceeds the full-read limit.") + self.note
        )


def read_workbook(path: Path, sheet: str | None, area: str | None) -> str:
    """One snapshot for this read after its caller resolves permission and takes the lock."""
    # Keep no parsed workbook across calls: current access alone cannot identify a grant's lifetime.
    view = WorkbookView(path.read_bytes(), keep_vba=path.suffix.lower() == ".xlsm")
    return view.read(sheet, area)
