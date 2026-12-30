"""Read the actual column spans, including implicit widths, from an XLSX."""

from __future__ import annotations

import zipfile
from copy import copy
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from .parts import sheet_parts

if TYPE_CHECKING:
    from openpyxl.worksheet.worksheet import Worksheet

_PARTS_NAMING_SHEETS = ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")


@dataclass
class Span:
    """One `<col>` element: a run of columns with the same width and look."""

    min: int
    max: int
    width: float | None = None
    look: dict[str, Any] = field(default_factory=dict)
    style: Any = None


def explicit_width_starts(path: Path | BytesIO, sheet_name: str) -> set[int]:
    """The first column of each `<col>` that carries a width; openpyxl gives one without a width
    (only hidden, styled or outlined) a width of 13, so the file itself is read."""
    with zipfile.ZipFile(path) as archive:
        part = sheet_parts({name: archive.read(name) for name in _PARTS_NAMING_SHEETS})
        if sheet_name not in part:
            return set()
        starts = set()
        with archive.open(part[sheet_name]) as stream:
            for _, element in ET.iterparse(stream, events=("start",)):
                if element.tag.endswith("}col") and element.get("width") is not None:
                    starts.add(int(element.get("min", "0")))
                elif element.tag.endswith("}sheetData"):
                    break
    return starts


def sheet_spans(sheet: Worksheet, width_starts: set[int]) -> list[Span]:
    """The sheet's columns as they are, with a width only where the file sets one."""
    from openpyxl.utils import column_index_from_string

    spans = []
    dimensions: dict[str, Any] = dict(sheet.column_dimensions)
    for letter, dimension in dimensions.items():
        first = dimension.min or column_index_from_string(letter)
        look = {
            "hidden": bool(dimension.hidden),
            "outlineLevel": dimension.outlineLevel or 0,
            "collapsed": bool(dimension.collapsed),
        }
        if dimension.bestFit:
            look["bestFit"] = True
        spans.append(
            Span(
                first,
                dimension.max or first,
                float(dimension.width or 0) if first in width_starts else None,
                look,
                copy(dimension._style) if dimension.has_style else None,
            )
        )
    return spans
