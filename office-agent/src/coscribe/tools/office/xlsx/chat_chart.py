from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

from .column_widths import displayed_text

_MAX_POINTS = 24
_MAX_SERIES = 4


def _cells(
    sheet: Any, address: str, minimum: int, maximum: int
) -> tuple[str, list[Any]]:
    from openpyxl.utils.cell import get_column_letter, range_boundaries

    left, top, right, bottom = range_boundaries(address)
    if (
        left is None or top is None or right is None or bottom is None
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


def _series(
    sheet: Any, address: str, length: int
) -> tuple[dict[str, object], list[bool]]:
    reference, cells = _cells(sheet, address, length + 1, length + 1)
    if len(cells) != length + 1:
        raise ValueError(f"Could not read all cells in {reference}.")
    values: list[float] = []
    formatted: list[str] = []
    percentages: list[bool] = []
    for cell in cells[1:]:
        value = cell.value
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or abs(value) > 1e100
        ):
            raise ValueError(f"{reference} needs a number in each cell after its heading.")
        values.append(value)
        number_format = cell.number_format or "General"
        display = displayed_text(value, number_format)
        formatted.append(display if len(display) <= 120 else str(value))
        percentages.append(number_format.count("%") == 1 and "%" in display)
    return {
        "name": _label(cells[0]),
        "range": reference,
        "values": values,
        "display": formatted,
    }, percentages


def read_chat_chart(
    path: Path,
    sheet_name: str,
    kind: Literal["bar", "line"],
    title: str,
    label_range: str,
    series_ranges: list[str],
    unit: str = "",
) -> dict[str, object]:
    from openpyxl import load_workbook

    if path.suffix.lower() != ".xlsx":
        raise ValueError("Chat charts use an .xlsx workbook.")
    if kind not in {"bar", "line"} or not 1 <= len(series_ranges) <= _MAX_SERIES:
        raise ValueError("Choose a bar or line chart with one to four series.")
    title, unit = title.strip(), unit.strip()
    if not title or len(title) > 120 or len(unit) > 40:
        raise ValueError("Use 1 to 120 characters for a title and up to 40 for a unit.")
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"Sheet {sheet_name!r} was not found in the workbook.")
        sheet = workbook[sheet_name]
        reference, label_cells = _cells(sheet, label_range, 2 if kind == "line" else 1, _MAX_POINTS)
        labels = [_label(cell) for cell in label_cells]
        if not labels:
            raise ValueError(f"No categories found in {reference}.")
        series = [_series(sheet, address, len(labels)) for address in series_ranges]
        percentages = [flag for _, flags in series for flag in flags]
        if any(percentages) and not all(percentages):
            raise ValueError("Use the same percentage or numeric scale for all chart data cells.")
        return {
            "version": 1,
            "kind": kind,
            "title": title,
            "unit": "%" if all(percentages) else unit,
            "percent": all(percentages),
            "sheet": sheet_name,
            "label_range": reference,
            "labels": labels,
            "series": [item for item, _ in series],
        }
    finally:
        workbook.close()
