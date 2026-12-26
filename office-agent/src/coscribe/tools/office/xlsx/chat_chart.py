from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

from .cell_text import displayed_text
from .column_widths import chart_number_scale

ChartKind = Literal["bar", "line", "stacked", "pie"]

_MAX_POINTS = 24
# One colour per slice, and the palette has eight that stay apart.
_MAX_SLICES = 8
_MAX_LINE_POINTS = 120
# A range this long is read only to be folded into its top categories.
_MAX_GROUPED = 500
_MAX_SERIES = 4
_NO_VALUE = (
    "{reference} needs a number in each cell after its heading. If those cells hold formulas, "
    "run RecalculateSpreadsheet first so the workbook stores their values."
)


def _cells(sheet: Any, address: str, minimum: int, maximum: int) -> tuple[str, list[Any]]:
    from openpyxl.utils.cell import get_column_letter, range_boundaries

    left, top, right, bottom = range_boundaries(address)
    if (
        left is None
        or top is None
        or right is None
        or bottom is None
        or not 1 <= left <= right <= 16_384
        or not 1 <= top <= bottom <= 1_048_576
        or (left != right and top != bottom)
        or not minimum <= max(right - left, bottom - top) + 1 <= maximum
    ):
        raise ValueError(f"Use a single row or column of {minimum} to {maximum} cells: {address}")
    rows = sheet.iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right)
    normalized = f"{get_column_letter(left)}{top}:{get_column_letter(right)}{bottom}"
    return normalized, [cell for row in rows for cell in row]


def _label(cell: Any) -> str:
    label = displayed_text(cell.value, cell.number_format or "General").strip()
    if not label or len(label) > 120:
        raise ValueError("Category and series labels must contain 1 to 120 characters.")
    return label


def _series(sheet: Any, address: str, length: int) -> tuple[dict[str, Any], set[str]]:
    reference, cells = _cells(sheet, address, length + 1, length + 1)
    if len(cells) != length + 1:
        raise ValueError(f"Could not read all cells in {reference}.")
    values: list[float] = []
    formatted: list[str] = []
    scales: set[str] = set()
    for cell in cells[1:]:
        value = cell.value
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or abs(value) > 1e100
        ):
            raise ValueError(_NO_VALUE.format(reference=reference))
        values.append(value)
        number_format = cell.number_format or "General"
        display = displayed_text(value, number_format).strip()
        formatted.append(display if len(display) <= 120 else str(value))
        scales.add(chart_number_scale(value, number_format))
    return {
        "name": _label(cells[0]),
        "range": reference,
        "values": values,
        "display": formatted,
        "format": cells[1].number_format or "General",
    }, scales


def _keep_top(
    labels: list[str], series: list[dict[str, Any]], top: int, rest_label: str
) -> tuple[list[str], int]:
    """Keep the `top` largest categories by the first series and add the rest up as one."""
    order = sorted(range(len(labels)), key=lambda i: series[0]["values"][i], reverse=True)
    kept, rest = order[:top], order[top:]
    for item in series:
        values = [item["values"][i] for i in kept]
        display = [item["display"][i] for i in kept]
        if rest:
            total = sum(item["values"][i] for i in rest)
            values.append(total)
            display.append(displayed_text(total, item["format"]).strip())
        item["values"], item["display"] = values, display
    return [labels[i] for i in kept] + ([rest_label] if rest else []), len(rest)


def read_chat_chart(
    path: Path,
    sheet_name: str,
    kind: ChartKind,
    title: str,
    label_range: str,
    series_ranges: list[str],
    unit: str = "",
    top: int = 0,
    rest_label: str = "Other",
) -> dict[str, object]:
    from coscribe_xlsx import open_workbook

    if path.suffix.lower() != ".xlsx":
        raise ValueError("Chat charts use an .xlsx workbook.")
    if kind not in {"bar", "line", "stacked", "pie"} or not 1 <= len(series_ranges) <= _MAX_SERIES:
        raise ValueError("Choose a bar, line, stacked or pie chart with one to four series.")
    if kind == "pie" and len(series_ranges) != 1:
        raise ValueError("A pie chart shows exactly one series.")
    shown = _MAX_SLICES if kind == "pie" else _MAX_POINTS
    if top and (kind == "line" or not 1 <= top < shown):
        raise ValueError(f"top keeps 1 to {shown - 1} categories of a {kind} chart.")
    title, unit, rest_label = title.strip(), unit.strip(), rest_label.strip()
    if not title or len(title) > 120 or len(unit) > 40 or not 0 < len(rest_label) <= 40:
        raise ValueError(
            "Use 1 to 120 characters for a title, up to 40 for a unit and 1 to 40 for rest_label."
        )
    most = _MAX_LINE_POINTS if kind == "line" else _MAX_GROUPED if top else shown
    workbook = open_workbook(path, read_only=True, data_only=True)
    try:
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"Sheet {sheet_name!r} was not found in the workbook.")
        sheet = workbook[sheet_name]
        try:
            reference, label_cells = _cells(sheet, label_range, 2 if kind == "line" else 1, most)
        except ValueError as exc:
            if kind == "line" or top:
                raise
            raise ValueError(
                f"{exc}. For more categories, pass top to keep the largest and add up the rest."
            ) from None
        labels = [_label(cell) for cell in label_cells]
        if not labels:
            raise ValueError(f"No categories found in {reference}.")
        series = [_series(sheet, address, len(labels)) for address in series_ranges]
        scales = {scale for _, observed in series for scale in observed}
        scales.discard("neutral_zero")
        if len(scales) != 1:
            raise ValueError("Use the same percentage or numeric scale for all chart data cells.")
        scale = scales.pop()
        items = [item for item, _ in series]
        if kind == "pie" and (
            any(v < 0 for v in items[0]["values"]) or not any(items[0]["values"])
        ):
            raise ValueError("A pie chart needs non-negative values that are not all zero.")
        grouped = 0
        if top and len(labels) > top:
            if scale != "number":
                raise ValueError("Percentages cannot be added up into one category; drop top.")
            labels, grouped = _keep_top(labels, items, top, rest_label)
        for item in items:
            del item["format"]
        return {
            "version": 1,
            "kind": kind,
            "title": title,
            "unit": "%" if scale != "number" else unit,
            "percent": scale == "fraction",
            "sheet": sheet_name,
            "label_range": reference,
            "labels": labels,
            "series": items,
            **({"grouped": grouped} if grouped else {}),
        }
    finally:
        workbook.close()
