"""Read the stored chart, its source cells and any independently supplied targets."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import cache
from itertools import chain
from typing import Any
from zipfile import ZipFile

from coscribe_ooxml import CHART_SCHEMA, ooxml_errors
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .compiler import PageReport

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_CX_CHART = "{http://schemas.microsoft.com/office/drawing/2014/chartex}chart"
_CX_REL = "http://schemas.microsoft.com/office/2014/relationships/chartEx"
_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_KEYS = {"slide", "shape", "chart", "workbook", "series", "role", "formula", "values"}


def _targets(text: str, slides: int) -> list[dict[str, Any]]:
    items = json.loads(text, parse_float=Decimal) if text else []
    if not isinstance(items, list):
        raise ValueError("expected_charts must be a JSON array")
    for item in items:
        if (
            not isinstance(item, dict)
            or set(item) != _KEYS
            or any(type(item[k]) is not int or item[k] < 1 for k in ("slide", "shape", "series"))
            or item["slide"] > slides
            or any(not isinstance(item[k], str) for k in ("chart", "workbook", "role", "formula"))
            or not isinstance(item["values"], list)
            or any(type(v) not in (int, Decimal, str, type(None)) for v in item["values"])
        ):
            raise ValueError("Invalid expected_charts target or missing slide")
    return items


def _related(part: Any, node: Any, kind: str) -> Any:
    rel = part.rels[node.get(_ID)]
    if rel.is_external or rel.reltype != kind:
        raise ValueError(f"expected an embedded {kind.split('/')[-1]} relationship")
    return rel.target_part


def _cells(workbook: Callable[[bool], Any], formula: str) -> list[Any]:
    from openpyxl.utils import range_boundaries
    from openpyxl.utils.datetime import to_excel

    sheet, sep, address = formula.rpartition("!")
    if not sep or "[" in sheet:
        raise ValueError("expected a local worksheet range")
    if sheet.startswith("'") and sheet.endswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    left, top, right, bottom = range_boundaries(address)
    if not left or not top or not right or not bottom or (top != bottom and left != right):
        raise ValueError("expected a row or column of cells")
    if not (left <= right <= 16384 and top <= bottom <= 1048576):
        raise ValueError("range outside the worksheet")
    book = workbook(True)
    if sheet not in book.sheetnames:
        # Excel finds a sheet whatever the case of its name, and allows no two that differ in it.
        alike = [name for name in book.sheetnames if name.casefold() == sheet.casefold()]
        sheet = alike[0] if len(alike) == 1 else sheet
    bounds = dict(min_row=top, max_row=bottom, min_col=left, max_col=right)
    values = []
    for row in book[sheet].iter_rows(**bounds):
        for cell in row:
            value = cell.value
            if isinstance(value, date | time | timedelta):
                serial: Callable[[date | time | timedelta, datetime], float] = to_excel
                value = serial(value, book.epoch)
            if cell.data_type in ("b", "e"):
                raise ValueError("boolean or error cell")
            values.append(value)
    # data_only returns None both for blanks and for formulas without a cached result.
    if None in values:
        rows = workbook(False)[sheet].iter_rows(**bounds)
        for cached, source in zip(values, chain.from_iterable(rows), strict=True):
            if cached is None and source.data_type == "f":
                raise ValueError(f"formula in {source.coordinate} has no cached value")
    # A read-only sheet can stop at the last populated row of a sparse range.
    values.extend([None] * ((bottom - top + 1) * (right - left + 1) - len(values)))
    return values


def _compare(ref: Any, workbook: Callable[[bool], Any], formula: str) -> tuple[list[Any], str]:
    cells = _cells(workbook, formula)
    numeric = ref.tag == _C + "numRef"
    cache = ref.find(_C + ("numCache" if numeric else "strCache"))
    if cache is None:
        raise ValueError("missing cache")
    size = cache.find(_C + "ptCount")
    if size is not None and int(size.get("val")) != len(cells):
        return cells, "cache point count differs from range length"
    # Omitted points stand for blank cells. XML order need not match the point indices.
    points: dict[int, Any] = {}
    for pt in cache.iterfind(_C + "pt"):
        index = int(pt.get("idx"))
        if index in points or not 0 <= index < len(cells):
            return cells, f"invalid cache point index {index}"
        text = pt.findtext(_C + "v")
        points[index] = Decimal(text) if numeric and text else text
    for i, cell in enumerate(cells):
        value = cell
        if isinstance(cell, int | float):
            value = Decimal(str(cell)) if numeric else str(cell)
        cells[i] = value
        if points.get(i) != value:
            return cells, f"point {i + 1} cache {points.get(i)!s} differs from workbook {value!s}"
    return cells, ""


def _read_data(chart: Any, result: dict[str, Any], page: PageReport) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    root = chart._element
    data = root.find(_C + "externalData")
    if data is None:
        raise ValueError("no embedded workbook reference")
    part = _related(chart, data, RT.PACKAGE)
    result["workbook"] = part.partname.lstrip("/")
    stream = io.BytesIO(part.blob)
    # A small PowerPoint part can itself expand into a very large spreadsheet.
    with ZipFile(stream) as archive:
        if sum(i.file_size for i in archive.infolist()) > 100 * 1024 * 1024:
            raise ValueError("workbook exceeds 100 MiB expanded")
    bindings = []
    series = {node: n for n, node in enumerate(root.iter(_C + "ser"), 1)}
    with ExitStack() as stack:

        @cache
        def workbook(data_only: bool) -> Any:
            book = load_workbook(
                io.BytesIO(part.blob), read_only=True, data_only=data_only, keep_links=False
            )
            stack.callback(book.close)
            return book

        for node in root.iter(_C + "f"):
            ref = node.getparent()
            formula = node.text or ""
            try:
                if ref.tag not in (_C + "numRef", _C + "strRef"):
                    raise ValueError("unsupported chart reference")
                values, mismatch = _compare(ref, workbook, formula)
            except (KeyError, ArithmeticError, ValueError) as exc:
                page.warnings.append(f"{result['chart']} {formula} unchecked: {exc}")
                result["incomplete"] = True
                continue
            owner = ref.getparent()
            role = owner.tag.removeprefix(_C)
            index = series.get(owner.getparent())
            if mismatch:
                page.errors.append(f"{result['chart']} {formula}: {mismatch}")
                result["data"] = "mismatch"
            bindings.append(dict(series=index, role=role, formula=formula, values=values))
    if not bindings:
        raise ValueError("no referenced ranges")
    result["ranges"] = [
        {k: b[k] for k in ("series", "role", "formula")} for b in bindings if b["series"]
    ]
    if not result.get("incomplete") and result["data"] != "mismatch":
        result["data"] = "consistent"
    return bindings


def _verify(
    result: dict[str, Any],
    bindings: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    page: PageReport,
) -> None:
    result["target"] = "not supplied"
    for target in targets:
        matching = [
            b for b in bindings if (b["series"], b["role"]) == (target["series"], target["role"])
        ]
        actual = result | (matching[0] if len(matching) == 1 else {})
        different = [k for k in target if target[k] != actual.get(k)]
        if different or result["data"] != "consistent":
            page.errors.append(
                f"Chart shape {result['shape']} failed expected {', '.join(different) or 'data'}"
            )
            result["target"] = "failed"
        elif result["target"] != "failed":
            result["target"] = "matched"


def check_charts(slides: Any, pages: list[PageReport], expected: str) -> list[dict[str, Any]]:
    targets = _targets(expected, len(pages))
    results: list[dict[str, Any]] = []
    for n, (slide, page) in enumerate(zip(slides, pages, strict=True), 1):
        for frame in slide._element.xpath(".//p:graphicFrame"):
            for node in frame.xpath("./a:graphic/a:graphicData/*"):
                if node.tag not in (_C + "chart", _CX_CHART):
                    continue
                shape = int(frame.xpath("./p:nvGraphicFramePr/p:cNvPr/@id")[0])
                result: dict[str, Any] = dict(
                    slide=n, shape=shape, schema="unchecked", data="unchecked"
                )
                bindings: list[dict[str, Any]] = []
                try:
                    extended = node.tag == _CX_CHART
                    chart = _related(slide.part, node, _CX_REL if extended else RT.CHART)
                    result["chart"] = chart.partname.lstrip("/")
                    if extended:
                        raise ValueError(f"unsupported ChartEx part {result['chart']}")
                    errors = ooxml_errors(chart._element, CHART_SCHEMA)
                    result["schema"] = "invalid" if errors else "valid"
                    if errors:
                        page.errors.append(f"{result['chart']} breaks dml-chart.xsd: {errors[0]}")
                    bindings = _read_data(chart, result, page)
                except Exception as exc:
                    result["incomplete"] = True
                    # Even a corrupt nested workbook must not hide another slide's findings.
                    page.warnings.append(f"Chart shape {shape} not checked fully: {exc}")
                wanted = [t for t in targets if t["slide"] == n and t["shape"] == shape]
                _verify(result, bindings, wanted, page)
                results.append(result)
    for target in targets:
        n, shape = target["slide"], target["shape"]
        if sum((r["slide"], r["shape"]) == (n, shape) for r in results) != 1:
            pages[n - 1].errors.append(f"Expected chart shape {shape} is missing or ambiguous")
    return results
