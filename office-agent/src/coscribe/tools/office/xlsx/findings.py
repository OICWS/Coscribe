"""The checker run after every block write, on the recalculated copy: what a reader would see
wrong, by cell. What the write caused is for the model to fix in the next call; what the
workbook had before it is only named, since nobody asked for that to change."""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coscribe_xlsx.columns import explicit_width_starts, sheet_spans

from .calc import recalculate
from .column_layout import column_width, sheet_default_width
from .column_widths import PADDING, needed_width

_LIMIT = 25
_OLDER_NAMED = 5
# The margins Excel keeps inside a column, 5 pixels of 7 to a character. `needed_width` asks for
# more, which is right for sizing a column but calls a value that fits cut off.
_MARGIN = 0.71
# A column of width w shows about 7w + 5 pixels; a default row is 20 pixels.
_PX_PER_CM = 96 / 2.54
_EMU_PER_CM = 360000
_ROW_PX = 20


@dataclass(frozen=True)
class Found:
    """One finding: on a cell, or on the sheet (`cell` then names where it starts, if anywhere).
    `text` follows the place in the line a write tool returns; `fix` is said only to CheckDocument
    where `text` does not already say it."""

    sheet: str
    text: str
    cell: str = ""
    on_sheet: bool = False
    severity: str = "error"
    fix: str = ""
    # How far the value is over its column, to tell whether a write made an older problem worse.
    over: float = 0.0

    def problem(self) -> tuple[str, str, str]:
        """What makes it the same problem before and after a write, without the widths in it."""
        return self.sheet, self.cell, self.text.partition(" (needs width")[0]

    def line(self) -> str:
        if self.on_sheet or not self.cell:
            return f"{self.sheet}: {self.text}"
        return f"{self.sheet}!{self.cell} {self.text}"


@dataclass
class Written:
    """What a write touched, for the checks that look only at it."""

    cells: dict[str, list[tuple[str, bool]]] = field(default_factory=dict)
    sheets_with_content: set[str] = field(default_factory=set)
    # The workbook as it was, under its new sheet names; None for a new one.
    before: Path | None = None

    def add(self, sheet: str, coordinate: str, looked: bool) -> None:
        self.cells.setdefault(sheet, []).append((coordinate, looked))


def _is_formula(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("=")


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _too_narrow(sheet: Any, shown: Any, path: Path) -> list[Found]:
    """Numbers shown as `###` and text cut off by a filled cell to its right."""
    from openpyxl.utils import get_column_letter

    spans = sheet_spans(sheet, explicit_width_starts(path, sheet.title))
    default = sheet_default_width(sheet)
    merged = {(r, c) for rng in sheet.merged_cells.ranges for r, c in rng.cells}
    found = []
    for row in sheet.iter_rows():
        dimension = sheet.row_dimensions.get(row[0].row)
        if dimension is not None and dimension.hidden:
            continue
        for cell in row:
            value = shown.cell(cell.row, cell.column).value
            if value in (None, "") or (cell.row, cell.column) in merged:
                continue
            width = column_width(spans, cell.column, default)
            if width == 0:  # Hidden spans and deliberately closed columns do not print.
                continue
            need = needed_width(value, cell.number_format) - PADDING + _MARGIN
            if need <= width or cell.alignment.wrap_text:
                continue
            letter = get_column_letter(cell.column)
            if not isinstance(value, str):
                found.append(
                    Found(
                        sheet.title,
                        f"prints as ### (needs width {need:.1f}, has {width:.1f})",
                        cell.coordinate,
                        fix=f"widen column {letter}",
                        over=need - width,
                    )
                )
            elif sheet.cell(cell.row, cell.column + 1).value not in (None, ""):
                found.append(
                    Found(
                        sheet.title,
                        f"text is cut off; widen column {letter} or wrap it",
                        cell.coordinate,
                        over=need - width,
                    )
                )
    return found


def _pattern_breaks(sheet: Any) -> list[Found]:
    """A typed number between formulas in its row or column: a total pasted where the rest
    are computed, which goes stale when an input changes."""
    found = []
    for row in sheet.iter_rows():
        for cell in row:
            if not _is_number(cell.value):
                continue
            r, c = cell.row, cell.column
            up, down = sheet.cell(r - 1, c).value if r > 1 else None, sheet.cell(r + 1, c).value
            left = sheet.cell(r, c - 1).value if c > 1 else None
            right = sheet.cell(r, c + 1).value
            if (_is_formula(up) and _is_formula(down)) or (
                _is_formula(left) and _is_formula(right)
            ):
                found.append(
                    Found(
                        sheet.title,
                        "is a typed number between formulas",
                        cell.coordinate,
                        severity="warning",
                        fix="compute it with a formula like its neighbours, unless it is an input",
                    )
                )
    return found


def _chart_cells(sheet: Any, chart: Any, spans: list[Any], default: float) -> tuple[int, ...]:
    """The rows and columns a chart covers: (first row, last row, first col, last col)."""
    anchor = chart.anchor
    start = getattr(anchor, "_from", None)
    if start is None:
        return ()
    if getattr(anchor, "to", None) is not None:
        return start.row + 1, anchor.to.row + 1, start.col + 1, anchor.to.col + 1
    # A chart read back from a file keeps its size in the anchor; `width` is openpyxl's default.
    ext = getattr(anchor, "ext", None)
    width_cm, height_cm = (
        (ext.width / _EMU_PER_CM, ext.height / _EMU_PER_CM) if ext else (chart.width, chart.height)
    )
    width_px, height_px = width_cm * _PX_PER_CM, height_cm * _PX_PER_CM
    col, used = start.col + 1, 0.0
    while used < width_px:
        used += 7 * column_width(spans, col, default) + 5
        col += 1
    row, used = start.row + 1, 0.0
    while used < height_px:
        height = sheet.row_dimensions[row].height if row in sheet.row_dimensions else None
        used += height * 96 / 72 if height else _ROW_PX
        row += 1
    return start.row + 1, row - 1, start.col + 1, col - 1


def _charts_over_cells(sheet: Any, path: Path) -> list[Found]:
    spans = sheet_spans(sheet, explicit_width_starts(path, sheet.title))
    default = sheet_default_width(sheet)
    found = []
    boxes: list[tuple[int, ...]] = []
    for chart in getattr(sheet, "_charts", []):
        cells = _chart_cells(sheet, chart, spans, default)
        if not cells:
            continue
        boxes.append(cells)
        top, bottom, first, last = cells
        covered = [
            cell.coordinate
            for row in sheet.iter_rows(min_row=top, max_row=bottom, min_col=first, max_col=last)
            for cell in row
            if cell.value not in (None, "")
        ]
        if covered:
            title = f" covers {len(covered)} filled cells ({', '.join(covered[:3])}...)"
            found.append(
                Found(sheet.title, f"a chart{title}; anchor it beside the table", covered[0], True)
            )
    return found + _charts_over_charts(sheet.title, boxes)


def _charts_over_charts(name: str, boxes: list[tuple[int, ...]]) -> list[Found]:
    """Charts anchored closer than their own height hide each other; a chart per question in a
    long sheet is placed by its question's row while each is taller than the rows between."""
    from openpyxl.utils.cell import get_column_letter

    found = []
    for i, (top, bottom, first, last) in enumerate(boxes):
        for other in boxes[i + 1 :]:
            if top <= other[1] and other[0] <= bottom and first <= other[3] and other[2] <= last:
                rows = bottom - top + 1
                found.append(
                    Found(
                        name,
                        f"the charts at {get_column_letter(first)}{top} and "
                        f"{get_column_letter(other[2])}{other[0]} overlap; each covers about "
                        f"{rows} rows, so give it that many or make it shorter with `size`",
                        f"{get_column_letter(first)}{top}",
                        True,
                    )
                )
    return found


def _look(cell: Any) -> tuple[Any, ...]:
    return (cell.number_format, bool(cell.font.bold), cell.fill.fgColor.rgb if cell.fill else None)


def _header_row(sheet: Any, column: int, headers: dict[int, int]) -> int:
    """The first filled row of a column: its header, which data below rightly looks unlike."""
    if column not in headers:
        headers[column] = next(
            (
                r
                for r in range(1, sheet.max_row + 1)
                if sheet.cell(r, column).value not in ("", None)
            ),
            0,
        )
    return headers[column]


def _unstyled_edits(workbook: Any, written: Written) -> list[Found]:
    """A new cell under a filled one that did not take its look, in a sheet that had content
    before: a row added to a user's table that looks unlike the rows above it."""
    found = []
    for name, cells in written.cells.items():
        if name not in written.sheets_with_content or name not in workbook.sheetnames:
            continue
        sheet = workbook[name]
        headers: dict[int, int] = {}
        for coordinate, looked in cells:
            cell = sheet[coordinate]
            if looked or cell.value in (None, "") or cell.row == 1:
                continue
            above = sheet.cell(cell.row - 1, cell.column)
            if above.value in (None, "") or above.row == _header_row(sheet, cell.column, headers):
                continue
            if _look(above) != _look(cell):
                found.append(
                    Found(
                        name,
                        f"does not look like {above.coordinate} above it; "
                        "give the block `like_row` or `like`",
                        coordinate,
                    )
                )
    return found


def check(workbook: Any, shown: Any, path: Path, written: Written) -> dict[str, Any]:
    """`workbook` holds the formulas, `shown` the recalculated values of the same file."""
    found = []
    for name in written.cells:
        if name in workbook.sheetnames:
            found += _sheet_findings(workbook[name], shown[name], path)
    before = _before(written.before, found) if written.before and found else {}
    older: list[Found] = []
    caused: list[Found] = []
    for finding in found:
        known = before.get(finding.problem())
        (caused if known is None or finding.over > known else older).append(finding)
    caused += _unstyled_edits(workbook, written)
    report: dict[str, Any] = {"findings": [f.line() for f in caused[:_LIMIT]]}
    if older:
        report["older_problems"] = _named(older)
    return report


def _before(path: Path, found: list[Found]) -> dict[tuple[str, str, str], float]:
    """The problems the sheets of `found` had before the write, with how far over each was."""
    from coscribe_xlsx import open_workbook

    workbook = open_workbook(str(path))
    names = {f.sheet for f in found} & set(workbook.sheetnames)
    shown = open_workbook(str(path), data_only=True)
    if any(
        _is_formula(cell.value) and shown[name][cell.coordinate].value is None
        for name in names
        for row in workbook[name].iter_rows()
        for cell in row
    ):
        # Many programs save formulas without their results. The results after the write are no
        # stand-in: the write may have changed what a formula reads.
        with tempfile.TemporaryDirectory(prefix="coscribe_xlsx_") as folder:
            copy = Path(folder) / path.name
            shutil.copyfile(path, copy)
            recalculate(copy)
            shown = open_workbook(str(copy), data_only=True)
    return {
        finding.problem(): finding.over
        for name in names
        for finding in _sheet_findings(workbook[name], shown[name], path)
    }


def _named(older: list[Found]) -> str:
    places = [f"{f.sheet}!{f.cell}" for f in older[:_OLDER_NAMED]]
    more = f" and {len(older) - len(places)} more" if len(older) > len(places) else ""
    return (
        f"The workbook had these layout problems before this edit: {', '.join(places)}{more}. "
        "Leave them as they are unless you made this workbook or the user asked for them."
    )


def sheet_findings(workbook: Any, shown: Any, path: Path) -> list[Found]:
    """What a reader would see wrong on every sheet of a finished workbook."""
    return [
        f for sheet in workbook.worksheets for f in _sheet_findings(sheet, shown[sheet.title], path)
    ]


def _sheet_findings(sheet: Any, shown: Any, path: Path) -> list[Found]:
    return (
        _too_narrow(sheet, shown, path) + _pattern_breaks(sheet) + _charts_over_cells(sheet, path)
    )
