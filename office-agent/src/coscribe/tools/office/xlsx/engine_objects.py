"""`EditSpreadsheet`'s operations executed with openpyxl: sheets, rows and columns, charts,
conditional formats, validations, print setup and names."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .column_layout import split_groups
from .helpers import split_sheet_ref

if TYPE_CHECKING:
    from openpyxl import Workbook
    from openpyxl.worksheet.worksheet import Worksheet


# Charts without axes: one series of slices.
PIE_KINDS = frozenset({"pie", "pie_of_pie", "bar_of_pie"})
_PALETTE = ["1F4E79", "ED7D31", "70AD47", "FFC000", "5B9BD5", "A5A5A5", "7030A0", "C00000"]


def _sheet(workbook: Workbook, name: str) -> Worksheet:
    if name not in workbook.sheetnames:
        raise ValueError(f"No sheet {name!r}; the workbook has {workbook.sheetnames}")
    sheet: Worksheet = workbook[name]
    return sheet


def _bounds(ref: str) -> tuple[int, int, int, int]:
    from openpyxl.utils.cell import range_boundaries

    min_col, min_row, max_col, max_row = range_boundaries(ref.replace("$", ""))
    if min_col is None or min_row is None or max_col is None or max_row is None:
        raise ValueError(f"{ref!r} is not a range like 'A1:C13'")
    return min_col, min_row, max_col, max_row


def _add_sheet(workbook: Workbook, op: dict[str, Any]) -> None:
    sheet = workbook.create_sheet(op["name"], op.get("index"))
    if op.get("tab_color"):
        sheet.sheet_properties.tabColor = op["tab_color"]


def _delete_sheet(workbook: Workbook, op: dict[str, Any]) -> None:
    workbook.remove(_sheet(workbook, op["sheet"]))


def _tab_color(workbook: Workbook, op: dict[str, Any]) -> None:
    _sheet(workbook, op["sheet"]).sheet_properties.tabColor = op["color"]


def _cols(workbook: Workbook, op: dict[str, Any]) -> None:
    from openpyxl.utils import column_index_from_string, get_column_letter

    sheet = _sheet(workbook, op["sheet"])
    first, _, last = str(op["cols"]).partition(":")
    start, end = column_index_from_string(first), column_index_from_string(last or first)
    split_groups(sheet, start, end)
    for index in range(start, end + 1):
        letter = get_column_letter(index)
        inherited = letter not in sheet.column_dimensions
        dimension = sheet.column_dimensions[letter]
        if "width" in op:
            dimension.width = float(op["width"])
        elif inherited:
            # Omit openpyxl's synthetic width, as in restore_inherited_widths.
            dimension.width = 0
        if "hidden" in op:
            dimension.hidden = bool(op["hidden"])


def _rows(workbook: Workbook, op: dict[str, Any]) -> None:
    sheet = _sheet(workbook, op["sheet"])
    first, _, last = str(op["rows"]).partition(":")
    for index in range(int(first), int(last or first) + 1):
        dimension = sheet.row_dimensions[index]
        if "height" in op:
            dimension.height = float(op["height"])
        if "hidden" in op:
            dimension.hidden = bool(op["hidden"])


def _freeze(workbook: Workbook, op: dict[str, Any]) -> None:
    from openpyxl.worksheet.views import Selection

    sheet = _sheet(workbook, op["sheet"])
    view = sheet.sheet_view
    # openpyxl adds a selection for each pane to those of the panes before, and Excel cannot
    # open a sheet with more than four.
    active = next(
        (s for s in view.selection if s.pane == (view.pane and view.pane.activePane)), None
    )
    kept = active or (view.selection[0] if view.selection else Selection())
    view.selection = [Selection(activeCell=kept.activeCell, sqref=kept.sqref)]
    view.pane = None
    sheet.freeze_panes = op.get("at") or None


def _merge(workbook: Workbook, op: dict[str, Any]) -> None:
    from openpyxl.worksheet.cell_range import CellRange

    sheet = _sheet(workbook, op["sheet"])
    if op.get("undo"):
        sheet.unmerge_cells(op["range"])
        return
    wanted = CellRange(op["range"])
    for merged in sheet.merged_cells.ranges:
        if merged.coord != wanted.coord and not merged.isdisjoint(wanted):
            raise ValueError(f"{wanted.coord} overlaps the merged cells {merged.coord}; undo those")
    sheet.merge_cells(op["range"])


def _chart_object(kind: str, stacked: bool, labels: bool, split: int = 3) -> Any:
    from openpyxl.chart import (
        AreaChart,
        BarChart,
        LineChart,
        PieChart,
        ProjectedPieChart,
        ScatterChart,
    )
    from openpyxl.chart.label import DataLabelList

    # Flags left unset read as shown in LibreOffice: series, category and value pile up. A pie's
    # slices are read as shares, so its labels name the slice and give its percent.
    pie = kind in ("pie", "pie_of_pie", "bar_of_pie")
    shown = (
        DataLabelList(
            showVal=not pie,
            showSerName=False,
            showCatName=pie,
            showLegendKey=False,
            showPercent=pie,
        )
        if labels
        else None
    )
    if kind in ("column", "bar"):
        return BarChart(
            barDir="col" if kind == "column" else "bar",
            grouping="stacked" if stacked else "clustered",
            overlap=100 if stacked else None,
            dLbls=shown,
        )
    if kind in ("pie_of_pie", "bar_of_pie"):
        # Excel's own pie of pie: the last `split` slices leave the main pie for a second pie (or
        # bar) joined to it by lines, in one chart; two pies side by side are two charts.
        return ProjectedPieChart(
            ofPieType="pie" if kind == "pie_of_pie" else "bar",
            splitType="pos",
            splitPos=split,
            dLbls=shown,
        )
    if kind == "scatter":
        return ScatterChart(scatterStyle="lineMarker", dLbls=shown)
    kinds = {"line": LineChart, "pie": PieChart, "area": AreaChart}
    return kinds[kind](dLbls=shown)


def _series_columns(ref: str, columns: list[str], *, separate_x: bool = False) -> list[int]:
    """Select y columns in caller order. A separate x range frees the first source column."""
    from openpyxl.utils import column_index_from_string

    min_col, _, max_col, _ = _bounds(ref)
    picked = [column_index_from_string(str(c).strip().upper()) for c in columns]
    first = min_col if separate_x else min_col + 1
    outside = [c for c, i in zip(columns, picked, strict=True) if not first <= i <= max_col]
    if outside:
        hint = "inside the source" if separate_x else "after its first (category) column"
        raise ValueError(
            f"`columns` {outside} are not series columns of {ref!r}: name letters {hint}"
        )
    return picked


def _chart_series(
    chart: Any,
    source: Worksheet,
    ref: str,
    kind: str,
    x: Worksheet | None = None,
    x_ref: str = "",
    columns: list[str] | None = None,
    by_rows: bool = False,
) -> None:
    from openpyxl.chart import Reference, Series

    min_col, min_row, max_col, max_row = _bounds(ref)
    if by_rows:
        if x is not None or columns:
            raise ValueError("`by_rows` uses row series; omit column selectors `x` and `columns`")
        _row_series(chart, source, (min_col, min_row, max_col, max_row), kind)
        return
    if columns and x is None:
        categories = Reference(source, min_col=min_col, min_row=min_row + 1, max_row=max_row)
        for col in _series_columns(ref, columns):
            values = Reference(source, min_col=col, min_row=min_row, max_row=max_row)
            if kind == "scatter":
                chart.series.append(Series(values, categories, title_from_data=True))
            else:
                chart.add_data(values, titles_from_data=True)
        if kind != "scatter":
            chart.set_categories(categories)
        return
    if x is not None:
        # With an independent x range, even the first source column can be a y series.
        if kind != "scatter":
            raise ValueError("`x` names a scatter chart's x values; other charts use `source`")
        x_col, x_top, x_last_col, x_bottom = _bounds(x_ref)
        if x_col != x_last_col or x_bottom - x_top != max_row - min_row - 1:
            raise ValueError(f"`x` {x_ref!r} is one column as long as the source's values")
        xs = Reference(x, min_col=x_col, min_row=x_top, max_row=x_bottom)
        selected = (
            _series_columns(ref, columns, separate_x=True)
            if columns
            else range(min_col, max_col + 1)
        )
        for col in selected:
            values = Reference(source, min_col=col, min_row=min_row, max_row=max_row)
            chart.series.append(Series(values, xs, title_from_data=True))
        return
    if max_col <= min_col or max_row <= min_row:
        raise ValueError(f"A chart's source {ref!r} needs a header row, categories and a series")
    categories = Reference(source, min_col=min_col, min_row=min_row + 1, max_row=max_row)
    if kind == "scatter":
        for col in range(min_col + 1, max_col + 1):
            values = Reference(source, min_col=col, min_row=min_row, max_row=max_row)
            chart.series.append(Series(values, categories, title_from_data=True))
        return
    data = Reference(source, min_col=min_col + 1, min_row=min_row, max_col=max_col, max_row=max_row)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)


def _row_series(chart: Any, source: Worksheet, box: tuple[int, int, int, int], kind: str) -> None:
    """A table laid out across: its first row holds the categories (a scatter's x values) and
    each row under it is a series named by its first cell. Charting it in place means a cell
    left empty is a gap in the chart, where a helper copy with NA() would show error cells."""
    from openpyxl.chart import Reference, Series

    min_col, min_row, max_col, max_row = box
    if max_col <= min_col or max_row <= min_row:
        raise ValueError(
            "A chart by rows needs a category row and a series row, each named in its first cell"
        )
    categories = Reference(source, min_col=min_col + 1, max_col=max_col, min_row=min_row)
    if kind == "scatter":
        for row in range(min_row + 1, max_row + 1):
            values = Reference(source, min_col=min_col, max_col=max_col, min_row=row)
            chart.series.append(Series(values, categories, title_from_data=True))
        return
    data = Reference(source, min_col=min_col, max_col=max_col, min_row=min_row + 1, max_row=max_row)
    chart.add_data(data, from_rows=True, titles_from_data=True)
    chart.set_categories(categories)


def _cached(workbook: Workbook, formula: str) -> list[Any] | None:
    """The values a chart reference names, or None when they are not known here: a formula's
    value waits for recalculation, and a reference may name a sheet that is gone."""
    from openpyxl.utils.cell import range_to_tuple

    name, (min_col, min_row, max_col, max_row) = range_to_tuple(formula)
    # The reference writes O'Brien as 'O''Brien'; range_to_tuple drops the outer quotes only.
    name = name.replace("''", "'")
    if name not in workbook.sheetnames:
        return None
    rows = workbook[name].iter_rows(min_row, max_row, min_col, max_col)
    values = [cell.value for row in rows for cell in row]
    if any(isinstance(v, str) and v.startswith("=") for v in values):
        return None
    return values


def _text_categories(workbook: Workbook, series: Any) -> None:
    """openpyxl names categories as numbers even when they are labels; Excel writes labels as
    text, and a reader that takes the reference's kind at its word shows none."""
    from openpyxl.chart.data_source import AxDataSource, StrRef

    ref = getattr(series.cat, "numRef", None)
    if ref is None:
        return
    values = _cached(workbook, ref.f)
    if values is not None and any(isinstance(v, str) for v in values):
        series.cat = AxDataSource(strRef=StrRef(f=ref.f))


def cache_series(workbook: Workbook, chart: Any) -> None:
    """Write each series' values and labels into the chart itself, as Excel does. A program that
    shows a chart without recalculating the workbook (a file preview, a web viewer, a checker
    that reads the chart part) otherwise finds a chart with no data. A cache that can't be known
    is dropped rather than left showing values the cells no longer hold."""
    from openpyxl.chart.data_source import NumData, NumVal, StrData, StrVal

    def numbers(ref: Any) -> None:
        if ref is None:
            return
        values = _cached(workbook, ref.f)
        if values is None or not all(isinstance(v, int | float) or v is None for v in values):
            ref.numCache = None
            return
        points = [NumVal(idx=i, v=v) for i, v in enumerate(values) if v is not None]
        ref.numCache = NumData(pt=points, ptCount=len(values))

    def labels(ref: Any) -> None:
        if ref is None:
            return
        values = _cached(workbook, ref.f)
        if values is None:
            ref.strCache = None
            return
        points = [StrVal(idx=i, v=str(v)) for i, v in enumerate(values) if v is not None]
        ref.strCache = StrData(pt=points, ptCount=len(values))

    for series in chart.series:
        _text_categories(workbook, series)
        for source in (series.val, series.yVal, series.xVal, series.cat):
            if source is None:
                continue
            numbers(getattr(source, "numRef", None))
            labels(getattr(source, "strRef", None))
        if series.tx is not None:
            labels(series.tx.strRef)


def refresh_chart_caches(workbook: Workbook) -> None:
    """Bring every chart's cached values in line with its cells, before each save: a cell that a
    later write changed would otherwise leave its chart showing the old value."""
    for sheet in workbook.worksheets:
        for chart in getattr(sheet, "_charts", []):
            cache_series(workbook, chart)


def _colours(given: list[str], count: int) -> list[str]:
    """The caller's colours, then the palette from where they stop, repeating as needed."""
    rest = _PALETTE[len(given) % len(_PALETTE) :] + _PALETTE[: len(given) % len(_PALETTE)]
    return [*given, *(rest * (count // len(rest) + 1))][:count]


def _colour_series(chart: Any, kind: str, given: list[str]) -> None:
    """A series left to the theme's colour depends on the theme the file carries, which a resave
    by another program can replace (a line chart then drew no line), so each gets one: a line or
    scatter series on its line only, a bar or area series as its fill, a pie's slices one by one."""
    from openpyxl.chart.marker import DataPoint, Marker
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties

    if kind in PIE_KINDS:
        if given and chart.series:
            chart.series[0].dPt.extend(
                DataPoint(idx=i, spPr=GraphicalProperties(solidFill=color))
                for i, color in enumerate(given)
            )
        return
    for series, color in zip(chart.series, _colours(given, len(chart.series)), strict=True):
        if kind == "scatter":
            # Excel's own scatter shows points, not a line joining them in table order.
            dot = GraphicalProperties(solidFill=color, ln=LineProperties(solidFill=color))
            series.marker = Marker(symbol="circle", size=6, spPr=dot)
            series.graphicalProperties.line = LineProperties(noFill=True)
        elif kind == "line":
            series.graphicalProperties.line.solidFill = color
            # Excel bends a line through its points when the file doesn't say.
            _set(series, smooth=False)
        else:
            series.graphicalProperties.solidFill = color
            if kind in ("column", "bar"):
                # Excel draws a negative bar white when the file doesn't say.
                _set(series, invertIfNegative=False)


def _rich(text: str | None, font: dict[str, Any] | None, bold: bool = False) -> Any:
    """A title or label as rich text in the chart's font: a title openpyxl writes from a plain
    string keeps the theme font, whatever the chart's own text properties say."""
    from openpyxl.chart.text import RichText, Text
    from openpyxl.drawing.text import Paragraph, ParagraphProperties, RegularTextRun

    run = RegularTextRun(t=text or "", rPr=_run_font(font, bold))
    body = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=_run_font(font, bold)), r=[run])])
    return Text(rich=body)


def _title(text: str | None, font: dict[str, Any] | None, bold: bool = False) -> Any:
    from openpyxl.chart.title import Title

    if not text:
        return None
    return Title(tx=_rich(text, font, bold), overlay=False) if font else text


def _split_some(chart: Any, given: int | None) -> None:
    """Leave the main pie a slice of its own: with every one in the second, it is one colour."""
    left, first, right, last = _bounds(chart.series[0].val.numRef.f.rsplit("!", 1)[-1])
    slices = max(last - first, right - left) + 1
    if slices < 2:
        raise ValueError("A second pie needs at least two slices: use kind `pie`")
    if given is not None and given >= slices:
        raise ValueError(f"`split` {given} moves all {slices} slices out of the main pie: lower it")
    _set(chart, splitPos=min(chart.splitPos, slices - 1))


def _keep_off_the_plot(chart: Any, kind: str) -> None:
    """Excel lays a title or a legend over the plot when the file doesn't say."""
    axes = [] if kind in PIE_KINDS else [chart.x_axis, chart.y_axis]
    for item in (chart.legend, *(owner.title for owner in (chart, *axes))):
        if item is not None:
            _set(item, overlay=False)


def _run_font(font: dict[str, Any] | None, bold: bool = False) -> Any:
    from openpyxl.drawing.text import CharacterProperties, Font

    props = CharacterProperties(b=bold)
    if font:
        if font.get("size"):
            props.sz = int(float(font["size"]) * 100)
        if font.get("latin"):
            props.latin = Font(typeface=font["latin"])
        if font.get("east_asian"):
            props.ea = Font(typeface=font["east_asian"])
    return props


def _text_props(font: dict[str, Any]) -> Any:
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.text import Paragraph, ParagraphProperties

    return RichText(
        p=[Paragraph(pPr=ParagraphProperties(defRPr=_run_font(font)), endParaRPr=_run_font(font))]
    )


def _point_labels(workbook: Workbook, chart: Any, ref: str, sheet: str, font: Any) -> None:
    """Each point of the first series named by the cell beside it (a quadrant chart's items),
    written as each label's own text so every reader shows the name, not the value."""
    from openpyxl.chart.label import DataLabelList

    from .chart_labels import label_class

    DataLabel = label_class()

    if not chart.series:
        return
    source_name, cells = split_sheet_ref(ref, sheet)
    min_col, min_row, max_col, max_row = _bounds(cells)
    names = [
        cell.value
        for row in _sheet(workbook, source_name).iter_rows(min_row, max_row, min_col, max_col)
        for cell in row
    ]
    labels = [
        DataLabel(
            idx=i,
            tx=_rich(str(name), font),
            dLblPos="r",
            showVal=False,
            showSerName=False,
            showCatName=False,
            showLegendKey=False,
            showPercent=False,
        )
        for i, name in enumerate(names)
        if name not in (None, "")
    ]
    chart.series[0].labels = DataLabelList(
        dLbl=labels,
        txPr=_text_props(font) if font else None,
        showVal=False,
        showSerName=False,
        showCatName=False,
        showLegendKey=False,
        showPercent=False,
    )


def _combined_label(chart: Any, ref: str, op: dict[str, Any]) -> None:
    """The projected wedge follows all source points, including those on the second pie."""
    from openpyxl.chart.label import DataLabelList

    from .chart_labels import label_class

    left, top, right, bottom = _bounds(ref)
    count = right - left if op.get("by_rows") else bottom - top
    hidden = dict(showVal=False, showCatName=False, showSerName=False, showLegendKey=False)
    label = label_class()(
        idx=count,
        tx=_rich(op["combined_label"], op.get("font")),
        showPercent=bool(op.get("labels")),
        **hidden,
    )
    labels = chart.series[0].labels
    if labels is None:
        labels = chart.dLbls
        if labels is None:
            labels = chart.dLbls = DataLabelList(showPercent=False, **hidden)
    labels.dLbl.append(label)


def _set(target: Any, **fields: Any) -> None:
    """Fields openpyxl reads only through its own descriptors when it writes the chart XML, set
    by name so a scan for names nothing reads does not count each one as dead code."""
    for name, value in fields.items():
        setattr(target, name, value)


def _axes(chart: Any, op: dict[str, Any]) -> None:
    """Fixed axis ends and steps, and where each axis crosses the other: a quadrant chart
    crosses them at the two means, which draws its dividing lines. Tick labels then stay at
    the plot's edge rather than following the axis into the middle."""
    for axis, name in ((chart.x_axis, "x"), (chart.y_axis, "y")):
        if f"{name}_min" in op:
            axis.scaling.min = float(op[f"{name}_min"])
        if f"{name}_max" in op:
            axis.scaling.max = float(op[f"{name}_max"])
        if f"{name}_step" in op:
            _set(axis, majorUnit=float(op[f"{name}_step"]))
    for axis, key in ((chart.y_axis, "x_cross"), (chart.x_axis, "y_cross")):
        if key in op:
            _set(axis, crossesAt=float(op[key]), crosses=None, tickLblPos="low")


_TEXT_NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?")


def _is_text_number(value: Any) -> bool:
    """A number written as text: "82", "1,240", "28.67%"."""
    return isinstance(value, str) and bool(_TEXT_NUMBER.fullmatch(value.strip()))


def _refuse_text_numbers(workbook: Workbook, chart: Any) -> None:
    """Excel plots a number written as text as 0. A chart must not retype the cells it shows:
    a code can lose its zeros, and another formula may compare the text."""
    from openpyxl.utils.cell import range_to_tuple

    found: list[str] = []
    for series in chart.series:
        for source in (series.val, series.yVal, series.xVal):
            ref = getattr(source, "numRef", None)
            if ref is None:
                continue
            name, (min_col, min_row, max_col, max_row) = range_to_tuple(ref.f)
            name = name.replace("''", "'")
            if name not in workbook.sheetnames:
                continue
            for row in workbook[name].iter_rows(min_row, max_row, min_col, max_col):
                found += [f"{name}!{c.coordinate}" for c in row if _is_text_number(c.value)]
    if found:
        shown = ", ".join(found[:8]) + (f" and {len(found) - 8} more" if len(found) > 8 else "")
        raise ValueError(
            f"{shown}: numbers written as text, which Excel plots as 0. Write them as numbers "
            'first (28.67% is 0.2867 with "num": "0.00%"), or name only number columns in `columns`'
        )


def _chart_source(source: str, default_sheet: str) -> tuple[str, str]:
    from openpyxl.utils.cell import range_boundaries

    message = (
        "Chart `source` takes one rectangular range. For separate series, use "
        'one range such as Data!A1:E3 with columns: ["B", "D"].'
    )
    # A comma or exclamation mark can belong to a quoted sheet name. Splitting
    # at the last ! alone would treat all preceding areas as part of the name.
    if not isinstance(source, str):
        raise ValueError(message)
    qualifier, bang, cells = source.rpartition("!")
    if any(c in qualifier for c in "[]:*?\\/"):
        raise ValueError(message)
    if bang and not re.fullmatch(r"'(?:[^']|'')+'|[^'!,]+", qualifier):
        raise ValueError(message)
    try:
        left, top, right, bottom = range_boundaries(cells)
    except ValueError:
        raise ValueError(message) from None
    if not (
        left and top and right and bottom and left <= right <= 16384 and top <= bottom <= 1048576
    ):
        raise ValueError(message)
    return split_sheet_ref(source, default_sheet)


def _chart(workbook: Workbook, op: dict[str, Any]) -> None:
    source_name, ref = _chart_source(op["source"], op["sheet"])
    sheet = _sheet(workbook, op["sheet"])
    chart = _chart_object(
        op["kind"], bool(op.get("stacked")), bool(op.get("labels")), int(op.get("split", 3))
    )
    x_sheet, x_ref = split_sheet_ref(op["x"], op["sheet"]) if op.get("x") else (None, "")
    _chart_series(
        chart,
        _sheet(workbook, source_name),
        ref,
        op["kind"],
        _sheet(workbook, x_sheet) if x_sheet else None,
        x_ref,
        op.get("columns"),
        bool(op.get("by_rows")),
    )
    _refuse_text_numbers(workbook, chart)
    if op["kind"] in ("pie_of_pie", "bar_of_pie"):
        _split_some(chart, op.get("split"))
    if op.get("legend") is False:
        chart.legend = None
    font = op.get("font")
    chart.title = _title(op.get("title"), font, bold=True)
    if op["kind"] not in PIE_KINDS:
        for axis, key in ((chart.x_axis, "x_title"), (chart.y_axis, "y_title")):
            axis.title = _title(op.get(key), font)
            if font:
                _set(axis, txPr=_text_props(font))
        chart.x_axis.delete = chart.y_axis.delete = False
        if op["kind"] == "scatter":
            # openpyxl puts both value axes on the left; a reader that finds the axes by their
            # side sees no horizontal one.
            _set(chart.x_axis, axPos="b")
        else:
            # Next to the axis, a category's name stands on its negative bar.
            _set(chart.x_axis, tickLblPos="low")
        if op.get("gridlines") is False:
            _set(chart.x_axis, majorGridlines=None)
            _set(chart.y_axis, majorGridlines=None)
        _axes(chart, op)
    _keep_off_the_plot(chart, op["kind"])
    _colour_series(chart, op["kind"], op.get("colors", []))
    if op.get("point_labels"):
        _point_labels(workbook, chart, op["point_labels"], source_name, font)
    if "combined_label" in op:
        _combined_label(chart, ref, op)
    width, height = op.get("size", [16, 8])
    chart.width, chart.height = float(width), float(height)
    # A chart already standing at that cell is the one being redone, not a second to stack on it.
    _remove_charts(sheet, op["at"])
    sheet.add_chart(chart, op["at"])


def _anchor_cell(chart: Any) -> str:
    from openpyxl.utils.cell import get_column_letter

    anchor = chart.anchor
    if isinstance(anchor, str):
        return anchor.replace("$", "").upper()
    start = getattr(anchor, "_from", None)
    return "" if start is None else f"{get_column_letter(start.col + 1)}{start.row + 1}"


def _remove_charts(sheet: Any, at: str) -> int:
    """Remove the charts whose top-left corner is the cell `at`, or every chart when it is empty."""
    wanted = at.replace("$", "").upper()
    kept = [c for c in sheet._charts if wanted and _anchor_cell(c) != wanted]
    removed = len(sheet._charts) - len(kept)
    sheet._charts = kept
    return removed


def _delete_chart(workbook: Workbook, op: dict[str, Any]) -> None:
    sheet: Any = _sheet(workbook, op["sheet"])
    if not _remove_charts(sheet, str(op.get("at", ""))):
        where = f" at {op['at']}" if op.get("at") else ""
        cells = sorted(filter(None, map(_anchor_cell, sheet._charts)))
        raise ValueError(f"No chart on {op['sheet']!r}{where}; its charts stand at {cells}")


def _scale(colors: list[str]) -> Any:
    from openpyxl.formatting.rule import ColorScale, FormatObject
    from openpyxl.styles.colors import Color

    kinds = [FormatObject(type="min")]
    if len(colors) == 3:
        kinds.append(FormatObject(type="percentile", val=50))
    kinds.append(FormatObject(type="max"))
    return ColorScale(cfvo=kinds, color=[Color(rgb=c) for c in colors])


def conditional_rule(op: dict[str, Any]) -> Any:
    from openpyxl.formatting.rule import DataBar, FormatObject, Rule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.styles.colors import Color
    from openpyxl.styles.differential import DifferentialStyle

    fill = PatternFill("solid", bgColor=op["fill"]) if op.get("fill") else None
    font = Font(color=op["color"]) if op.get("color") else None
    style = DifferentialStyle(fill=fill, font=font)
    rule = op["rule"]
    if rule == "color_scale":
        colors = (op.get("colors") or ["F8696B", "FFEB84", "63BE7B"])[:3]
        return Rule(type="colorScale", colorScale=_scale(colors))
    if rule == "data_bar":
        color = Color(rgb=(op.get("colors") or ["638EC6"])[0])
        bar = DataBar(cfvo=[FormatObject(type="min"), FormatObject(type="max")], color=color)
        return Rule(type="dataBar", dataBar=bar)
    if rule == "cell":
        values = [str(v) for v in op.get("values", [])]
        operator = op.get("operator", "greaterThan")
        return Rule(type="cellIs", operator=operator, formula=values, dxf=style)
    if rule == "formula":
        return Rule(type="expression", formula=[str(op["formula"]).lstrip("=")], dxf=style)
    return Rule(type="top10", rank=int(op.get("rank", 10)), dxf=style)


def _conditional(workbook: Workbook, op: dict[str, Any]) -> None:
    _sheet(workbook, op["sheet"]).conditional_formatting.add(op["range"], conditional_rule(op))


def validation_rule(op: dict[str, Any]) -> Any:
    from openpyxl.worksheet.datavalidation import DataValidation

    if "list" in op:
        items = [str(v) for v in op["list"]]
        if divided := [item for item in items if "," in item]:
            raise ValueError(
                f"Excel would split {divided[0]!r} at its comma into several choices; write the "
                "choices to cells and give their range as `source`"
            )
        formula = '"' + ",".join(items).replace('"', '""') + '"'
    else:
        formula = str(op["source"]) if str(op["source"]).startswith("=") else "=" + op["source"]
    message = str(op["message"]) if op.get("message") else None
    validation = DataValidation(
        type="list",
        formula1=formula,
        allow_blank=True,
        error=message,
        showErrorMessage=message is not None,
    )
    validation.add(op["range"])
    return validation


def _validation(workbook: Workbook, op: dict[str, Any]) -> None:
    _sheet(workbook, op["sheet"]).add_data_validation(validation_rule(op))


def _print(workbook: Workbook, op: dict[str, Any]) -> None:
    sheet = _sheet(workbook, op["sheet"])
    if "landscape" in op:
        sheet.page_setup.orientation = "landscape" if op["landscape"] else "portrait"
    if op.get("fit_width"):
        from openpyxl.worksheet.properties import PageSetupProperties

        if sheet.sheet_properties.pageSetUpPr is None:
            sheet.sheet_properties.pageSetUpPr = PageSetupProperties()
        _set(sheet.sheet_properties.pageSetUpPr, fitToPage=True)
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = int(op["fit_width"]), 0
    if op.get("repeat_rows"):
        sheet.print_title_rows = str(op["repeat_rows"])
        sheet.defined_names.pop("_xlnm.Print_Titles", None)
    if op.get("area"):
        sheet.print_area = str(op["area"])
        # One worked out by a formula would stand beside it.
        sheet.defined_names.pop("_xlnm.Print_Area", None)


def _name(workbook: Workbook, op: dict[str, Any]) -> None:
    from openpyxl.workbook.defined_name import DefinedName

    ref = str(op["ref"]).lstrip("=")
    # Excel takes Budget and BUDGET for one name.
    for known in list(workbook.defined_names):
        if known.casefold() == str(op["name"]).casefold():
            del workbook.defined_names[known]
    workbook.defined_names[str(op["name"])] = DefinedName(str(op["name"]), attr_text=ref)


APPLY: dict[str, Callable[[Workbook, dict[str, Any]], None]] = {
    "add_sheet": _add_sheet,
    "delete_sheet": _delete_sheet,
    "tab_color": _tab_color,
    "cols": _cols,
    "rows": _rows,
    "freeze": _freeze,
    "merge": _merge,
    "chart": _chart,
    "delete_chart": _delete_chart,
    "conditional": _conditional,
    "validation": _validation,
    "print": _print,
    "name": _name,
}


def apply_ops(
    workbook: Workbook,
    ops: list[dict[str, Any]],
    checkboxes: Callable[[Workbook, dict[str, Any]], None] = lambda *_: None,
) -> None:
    """In the order given, because an operation may need what an earlier one made. The sheets
    are renamed already (`sheet_names.py`)."""
    from openpyxl.utils.exceptions import CellCoordinatesException

    known = {**APPLY, "checkboxes": checkboxes, "rename_sheet": lambda *_: None}
    for index, op in enumerate(ops):
        try:
            known[op["op"]](workbook, op)
        except (ValueError, KeyError, TypeError, CellCoordinatesException) as exc:
            raise ValueError(f"ops[{index}] ({op['op']}): {exc}") from None
