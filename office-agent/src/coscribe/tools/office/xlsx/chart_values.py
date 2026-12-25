"""Fill numeric chart points from the same evaluated cells saved in the worksheet."""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..._file_locks import write_atomically

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _numbers(ref: str, formulas: Any, values: Any) -> list[float | None] | None:
    from datetime import date, time, timedelta

    from openpyxl.utils.cell import range_to_tuple
    from openpyxl.utils.datetime import to_excel

    try:
        name, (left, top, right, bottom) = range_to_tuple(ref)
    except ValueError:
        return None
    name = name.replace("''", "'")
    if name not in formulas or None in (left, top, right, bottom):
        return None
    # The first save caches plain numbers and blanks. Mixed literal series
    # need the same gap handling as series containing formulas.
    if not any(
        c.data_type != "n" and left <= c.column <= right and top <= c.row <= bottom
        for c in formulas[name]._cells.values()
    ):
        return None
    points: list[float | None] = []
    for row in values[name].iter_rows(top, bottom, left, right):
        for cell in row:
            value = cell.value
            # An evaluated empty string is None with t="str". Only a missing
            # result is unverified. A known nonnumeric point still takes a slot.
            if (
                value is None
                and cell.data_type != "str"
                and formulas[name][cell.coordinate].data_type == "f"
            ):
                raise ValueError(f"Chart value unverified at {name}!{cell.coordinate}")
            if isinstance(value, date | time | timedelta):
                # data_only interprets a numeric cell using its display format.
                serial: Callable[[date | time | timedelta, Any], float] = to_excel
                points.append(serial(value, values.epoch))
            elif isinstance(value, int | float) and not isinstance(value, bool):
                points.append(value)
            else:
                points.append(None)
    return points


def fill_points(root: Any, formulas: Any, values: Any) -> bool:
    from lxml import etree

    changed = False
    for ref in root.iter(_C + "numRef"):
        if ref.getparent().tag not in {_C + name for name in ("val", "xVal", "yVal")}:
            continue
        points = _numbers(ref.findtext(_C + "f") or "", formulas, values)
        if points is None:
            continue
        old = ref.find(_C + "numCache")
        if old is not None:
            ref.remove(old)
        cache = etree.SubElement(ref, _C + "numCache")
        etree.SubElement(cache, _C + "ptCount", val=str(len(points)))
        for index, value in enumerate(points):
            if value is not None:
                point = etree.SubElement(cache, _C + "pt", idx=str(index))
                etree.SubElement(point, _C + "v").text = str(value)
        changed = True
    return changed


def fill_chart_values(path: Path, formulas: Any, values: Any) -> None:
    """Patch just the charts. A second openpyxl save would discard the formula caches."""
    from lxml import etree

    if not any(s._charts for s in formulas.worksheets):
        return
    with zipfile.ZipFile(path) as archive:
        updates = {}
        for name in archive.namelist():
            if name.startswith("xl/charts/chart") and name.endswith(".xml"):
                root = etree.fromstring(archive.read(name))
                if fill_points(root, formulas, values):
                    updates[name] = etree.tostring(root, encoding="UTF-8")
    if not updates:
        return

    def patch(target: Path) -> None:
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(target, "w") as dst:
            for info in src.infolist():
                dst.writestr(info, updates.get(info.filename) or src.read(info))

    write_atomically(path, patch)
