"""Column widths for the xlsx tools: a column is widened to what it shows, never narrowed."""

from __future__ import annotations

import re
import zipfile
from copy import copy
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from coscribe_xlsx.columns import Span, explicit_width_starts, sheet_spans

from .column_widths import DEFAULT_WIDTH, MAX_WIDTH, needed_width

if TYPE_CHECKING:
    from collections.abc import Callable

    from openpyxl.worksheet.worksheet import Worksheet


def restore_inherited_widths(path: Path, sheet: Worksheet) -> None:
    """Undo openpyxl's synthetic widths before an edit can set real ones."""
    from openpyxl.utils.units import DEFAULT_COLUMN_WIDTH

    candidates = [
        dim for dim in sheet.column_dimensions.values() if dim.width == DEFAULT_COLUMN_WIDTH
    ]
    if candidates:
        explicit = explicit_width_starts(path, sheet.title)
        for dim in candidates:
            if dim.min not in explicit:
                # A falsy width omits both width and customWidth, as in apply_spans.
                dim.width = 0


def _span_at(spans: list[Span], column: int) -> Span | None:
    return next((span for span in spans if span.min <= column <= span.max), None)


def default_width(default_col_width: float | None, base_col_width: float | None) -> float:
    """The width of a column the file gives none, from the sheet's `<sheetFormatPr>`."""
    if default_col_width:
        return float(default_col_width)
    # Excel's 8.43 is a base of 8 digits plus the cell margins; other bases keep those margins.
    if base_col_width:
        return round(DEFAULT_WIDTH - 8 + float(base_col_width), 2)
    return DEFAULT_WIDTH


def sheet_default_width(sheet: Worksheet) -> float:
    return default_width(sheet.sheet_format.defaultColWidth, sheet.sheet_format.baseColWidth)


def _shown_width(span: Span | None, default: float) -> float:
    if span is None:
        return default
    if span.look.get("hidden"):
        return 0.0
    return default if span.width is None else span.width


def column_width(spans: list[Span], column: int, default: float) -> float:
    """The width a column shows, 0 when it is hidden."""
    return _shown_width(_span_at(spans, column), default)


def _own_span(spans: list[Span], column: int) -> Span:
    """The span of `column` alone, split out of the range it was part of."""
    for i, span in enumerate(spans):
        if span.min <= column <= span.max:
            own = replace(span, min=column, max=column, look=dict(span.look))
            pieces = [replace(span, max=column - 1)] if span.min < column else []
            pieces.append(own)
            if column < span.max:
                pieces.append(replace(span, min=column + 1))
            spans[i : i + 1] = pieces
            return own
    spans.append(own := Span(column, column))
    return own


def widen(spans: list[Span], needed: dict[int, float], default: float) -> bool:
    """Give each column the width it needs, capped, unless it already has more; a hidden or
    zero-width column is left as someone made it."""
    changed = False
    for column, width in sorted(needed.items()):
        span = _span_at(spans, column)
        if span is not None and (span.look.get("hidden") or span.width == 0):
            continue
        target = round(min(width, MAX_WIDTH), 2)
        if target > _shown_width(span, default):
            _own_span(spans, column).width = target
            changed = True
    return changed


def _empty(value: Any) -> bool:
    return value is None or value == ""


def _spill_room(
    column: int, last: int, empty_at: Callable[[int], bool], shown: Callable[[int], float]
) -> float:
    """How wide text in `column` can print: text runs on over the empty cells to its right, up to
    the sheet's last column (where a printed page cuts it)."""
    room, right = shown(column), column + 1
    while right <= last and empty_at(right):
        room += shown(right)
        right += 1
    return room


def _exact_width_dimension() -> type:
    from openpyxl.worksheet.dimensions import ColumnDimension

    class ExactWidth(ColumnDimension):
        # openpyxl leaves out every falsy attribute, so a width of 0 (a column someone closed)
        # would come back at the default width.
        def __iter__(self) -> Any:
            yield from super().__iter__()
            yield "width", "0"
            yield "customWidth", "1"

    return ExactWidth


def apply_spans(sheet: Worksheet, spans: list[Span]) -> None:
    """Replace the sheet's column dimensions with `spans`."""
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.dimensions import ColumnDimension

    sheet.column_dimensions.clear()
    for span in sorted(spans, key=lambda s: s.min):
        if span.width is None and not (any(span.look.values()) or span.style):
            continue
        letter = get_column_letter(span.min)
        kind = _exact_width_dimension() if span.width == 0 else ColumnDimension
        dimension: Any = kind(
            sheet, index=letter, width=span.width or 0, min=span.min, max=span.max, **span.look
        )
        if span.style is not None:
            dimension._style = copy(span.style)
        sheet.column_dimensions[letter] = dimension


def _cell_needed(sheet: Worksheet, spans: list[Span], cell: Any, value: Any) -> float:
    """The width `cell` needs in its own column: 0 for a merged cell, and for text no longer than
    the empty cells to its right that it runs on over."""
    width = needed_width(value, cell.number_format)
    if not isinstance(value, str):
        return width

    def empty_at(column: int) -> bool:
        # Read, not `sheet.cell()`, which would create the neighbour.
        right = sheet._cells.get((cell.row, column))
        return right is None or _empty(right.value)

    def shown(column: int) -> float:
        return _shown_width(_span_at(spans, column), sheet_default_width(sheet))

    return width if width > _spill_room(cell.column, sheet.max_column, empty_at, shown) else 0.0


def widen_for_values(
    sheet: Worksheet,
    values: Any,
    cells: list[Any],
    width_starts: set[int],
    like_left: set[int] | None = None,
) -> None:
    """Widen the columns of `cells` to show each value under the cell's number format. `values`
    is the same sheet loaded with the computed values, for formula cells; without it a formula
    is not measured."""
    spans = sheet_spans(sheet, width_starts)
    needed = _needed(sheet, spans, values, cells, like_left)
    if widen(spans, needed, sheet_default_width(sheet)):
        apply_spans(sheet, spans)


def split_groups(sheet: Worksheet, start: int, end: int) -> None:
    """Take the columns `start` to `end` out of any run they are part of. A second `<col>` for a
    column in a run gives it two widths, and programs differ in which one they use."""
    dimensions: list[Any] = list(sheet.column_dimensions.values())
    runs = [d for d in dimensions if d.min and d.max and d.min < d.max]
    if not any(run.min <= end and run.max >= start for run in runs):
        return
    spans = sheet_spans(sheet, {d.min for d in dimensions if d.min and d.width})
    for column in range(start, end + 1):
        if _span_at(spans, column):
            _own_span(spans, column)
    apply_spans(sheet, spans)


def widen_in_file(
    path: Path,
    sheet: Worksheet,
    cells: list[Any],
    width_starts: set[int],
    like_left: set[int] | None = None,
) -> None:
    """The same for a file that was not written from `sheet`, which has the new values."""
    needed = _needed(sheet, sheet_spans(sheet, width_starts), None, cells, like_left)
    _patch_cols(path, sheet.title, needed, sheet_default_width(sheet))


def _needed(
    sheet: Worksheet,
    spans: list[Span],
    values: Any,
    cells: list[Any],
    like_left: set[int] | None,
) -> dict[int, float]:
    needed: dict[int, float] = {}
    merged = [tuple(merged.bounds) for merged in sheet.merged_cells.ranges]
    # Use the neighbour's width as a minimum only for a new column with no own layout.
    for column in like_left or ():
        left = _span_at(spans, column - 1)
        if left and left.width and not left.look.get("hidden") and not _span_at(spans, column):
            needed[column] = left.width
    for cell in cells:
        if cell.data_type == "f" and values is None:
            continue
        # A merged cell has the room of all the columns it covers.
        if any(c1 <= cell.column <= c2 and r1 <= cell.row <= r2 for c1, r1, c2, r2 in merged):
            continue
        value = values[cell.coordinate].value if cell.data_type == "f" else cell.value
        needed[cell.column] = max(
            needed.get(cell.column, 0.0), _cell_needed(sheet, spans, cell, value)
        )
    return needed


def _col_xml(span: Span) -> str:
    sized = {} if span.width is None else {"width": f"{span.width:.15g}", "customWidth": "1"}
    look = {k: "1" if v is True else str(v) for k, v in span.look.items() if v is not False}
    attributes = {**look, "min": str(span.min), "max": str(span.max), **sized}
    return ET.tostring(ET.Element("col", attributes), encoding="unicode")


def _xml_spans(cols: str) -> list[Span]:
    spans = []
    for col in ET.fromstring(cols) if cols else []:
        look: dict[str, Any] = {
            k: v for k, v in col.attrib.items() if k not in ("min", "max", "width", "customWidth")
        }
        look["hidden"] = look.get("hidden") in ("1", "true")
        size = col.get("width")
        first, last = int(col.get("min", "0")), int(col.get("max", "0"))
        spans.append(Span(first, last, float(size) if size else None, look))
    return spans


def _patch_cols(path: Path, sheet_name: str, needed: dict[int, float], default: float) -> None:
    """Widen columns of `sheet_name` in the saved file by rewriting its `<cols>` only: an openpyxl
    save would drop every computed value."""
    from coscribe_xlsx.parts import sheet_parts

    with zipfile.ZipFile(path) as archive:
        entries = {info.filename: archive.read(info.filename) for info in archive.infolist()}
        infos = archive.infolist()
    part = sheet_parts(entries).get(sheet_name)
    if part is None:
        return
    xml = entries[part].decode("utf-8")
    found = re.search(r"<cols>.*?</cols>|<cols/>", xml, re.DOTALL)
    start = found.start() if found else xml.find("<sheetData")
    end = found.end() if found else start
    spans = _xml_spans(found.group(0) if found else "")
    if start < 0 or not widen(spans, needed, default):
        return
    columns = "".join(_col_xml(span) for span in sorted(spans, key=lambda span: span.min))
    entries[part] = f"{xml[:start]}<cols>{columns}</cols>{xml[end:]}".encode()
    patched = path.with_name(path.name + ".cols")
    with zipfile.ZipFile(patched, "w", zipfile.ZIP_DEFLATED) as archive:
        for info in infos:
            archive.writestr(info, entries[info.filename])
    patched.replace(path)


def widen_after_recalc(path: Path, sheet_name: str, formula_cells: list[str]) -> None:
    """Widen the columns of `formula_cells` to the values computed for them."""
    from coscribe_xlsx import open_workbook

    if not formula_cells:
        return
    values = open_workbook(str(path), data_only=True)
    try:
        sheet = values[sheet_name]
        default = sheet_default_width(sheet)
        needed: dict[int, float] = {}
        for coordinate in formula_cells:
            cell = sheet[coordinate]
            needed[cell.column] = max(
                needed.get(cell.column, 0.0), needed_width(cell.value, cell.number_format)
            )
    finally:
        values.close()
    _patch_cols(path, sheet_name, needed, default)
