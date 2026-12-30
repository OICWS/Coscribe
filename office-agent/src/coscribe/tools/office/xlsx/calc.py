"""Host-only recalculation for a workbook already on the App's private stage."""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from coscribe_xlsx.calc import (
    _ERRORS_LISTED,
    _UNCHECKED,
    _split,
    as_cached,
    evaluate,
    put_result,
    report_errors,
)
from coscribe_xlsx.calc import NO_PREDICTIONS as NO_PREDICTIONS
from coscribe_xlsx.parts import NAMESPACE as _NAMESPACE
from coscribe_xlsx.parts import located_cells, sheet_parts
from coscribe_xlsx.precedents import Fields, Precedents

from ..._file_locks import write_atomically


def _add_cell(sheet: Any, address: str) -> Any:
    """A new cell in its place, for a result where the file has none yet."""
    from lxml import etree

    number, column = _split(address)
    data = sheet.find(f"{_NAMESPACE}sheetData")
    rows = {int(float(row.get("r", "0"))): row for row in data}
    if number not in rows:
        rows[number] = etree.Element(f"{_NAMESPACE}row", r=str(number))
        data.insert(sum(other < number for other in rows if other != number), rows[number])
    row = rows[number]
    row.attrib.pop("spans", None)
    cell = etree.Element(f"{_NAMESPACE}c", r=address)
    row.insert(sum(_split(c.get("r"))[1] < column for c in row if c.get("r")), cell)
    return cell


def _write_values(path: Path, values: dict[str, dict[str, Any]]) -> int:
    """Put the results in the file, and say how many of them have a formula."""
    from lxml import etree

    formulas = 0

    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        entries = {info.filename: archive.read(info.filename) for info in infos}
    parts = sheet_parts(entries)
    for sheet, cells in values.items():
        part = parts.get(sheet)
        if part is None or part not in entries:
            continue
        root = etree.fromstring(entries[part])
        found = dict(located_cells(root))
        for address, value in cells.items():
            cell = found[address] if address in found else _add_cell(root, address)
            formulas += cell.find(f"{_NAMESPACE}f") is not None
            put_result(cell, value)
        entries[part] = etree.tostring(
            root, xml_declaration=True, encoding="UTF-8", standalone=True
        )

    def write(patched: Path) -> None:
        with zipfile.ZipFile(patched, "w", zipfile.ZIP_DEFLATED) as archive:
            for info in infos:
                archive.writestr(info, entries[info.filename])

    write_atomically(path, write)
    return formulas


def recalculate(
    path: Path,
    *,
    before: Fields | None = None,
    cache_source: Callable[[], Fields] | None = None,
    original: Path | None = None,
) -> dict[str, Any]:
    """Compute every formula of `path` and write the values into it. The report has the shape
    the xlsx tools always returned: `status`, `total_formulas`, `total_errors`,
    `error_locations` by error code, and `unchecked` for the cells the engine could not
    compute. For edits, report only errors absent from the original caches."""
    dynamic = {
        (sheet, *_split(address))
        for sheet, kind, address in before or ()
        if kind == "cell metadata"
    }
    values, unchecked, problem = evaluate(path, dynamic, original)
    if problem is not None and not unchecked:
        return {"status": "skipped", "skipped_reason": problem}
    unchanged = []
    if unchecked and (before is not None or cache_source is not None):
        from coscribe_xlsx import open_workbook

        source = cache_source() if cache_source is not None else before
        assert source is not None
        computed = {
            (sheet, "recalculated", address): (kind or "n", text)
            for sheet, cells in values.items()
            for address, value in cells.items()
            for text, kind in [as_cached(value)]
        }
        book = open_workbook(path)
        inputs = Precedents(book, source, computed)
        remaining = []
        for where in unchecked:
            sheet, _, address = where.rpartition("!")
            cell = book[sheet][address]
            # A 1904 warning elsewhere must not invalidate an unrelated table
            # cache. Equally, a saved date value cannot clear that warning.
            if (problem is None or inputs.epoch_independent(cell)) and inputs.unchanged(cell):
                kind, text = source[sheet, "recalculated", address]
                values.setdefault(sheet, {})[address] = (text, kind)
                unchanged.append(where)
            else:
                remaining.append(where)
        unchecked = remaining
    total = len(unchecked) + (_write_values(path, values) if values else 0)
    report = report_errors(values, total, before)
    total_errors = report["total_errors"]
    if unchanged:
        report["unchanged"] = unchanged
    if unchecked:
        if not total_errors:
            report["status"] = "incomplete"
        # A long calculated column can otherwise hide a later summary sheet.
        why = problem or _UNCHECKED
        if len(unchecked) > _ERRORS_LISTED:
            why += f" {len(unchecked) - _ERRORS_LISTED} more cells are unverified."
            half = _ERRORS_LISTED // 2
            unchecked = unchecked[:half] + unchecked[-half:]
        report["unchecked"] = {"cells": unchecked, "why": f"{why} {NO_PREDICTIONS}"}
    return report
