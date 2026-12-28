"""Formula values without Excel or LibreOffice (decision 0012): IronCalc evaluates the saved
workbook in-process, and each formula cell gets its computed value written into the file.

openpyxl writes a formula with no cached value, so a viewer that does not calculate (a file
preview, a phone, a script reading values) saw blanks. Writing the values here fills that
gap without changing the workbook's on-open calculation policy."""

from __future__ import annotations

import math
import re
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from coscribe_xlsx.parts import NAMESPACE as _NAMESPACE
from coscribe_xlsx.parts import located_cells, sheet_parts

from ..._file_locks import write_atomically
from .affected import Cell, Reached, Unsupported
from .calc_limits import Array, Limits, unverified_array_aggregate
from .precedents import Fields, Precedents

_ERRORS_LISTED = 20
_WORKBOOK = ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")
_CELL = r"\$?[A-Z]{1,3}\$?\d+"
_REFERENCE = re.compile(
    rf"^(?:.+!)?(?:{_CELL}(?::{_CELL})?|\$?[A-Z]{{1,3}}:\$?[A-Z]{{1,3}}|\$?\d+:\$?\d+)$",
    re.IGNORECASE,
)
_HIDDEN_ROW = re.compile(rb"""<(?:\w+:)?row\s[^>]*\bhidden=["'](?:1|true)""")
_UNCHECKED = (
    "The built-in calculator could not verify these formulas (an unknown function, an array "
    "formula that changes its size, a conditional total or count, a total over rows hidden "
    "by a filter and by hand, or a workbook set to precision as displayed)."
)
NO_PREDICTIONS = "Do not report cached values or predict results for these cells."


class CellError(str):
    """An error value (`#DIV/0!`), written with `t="e"`."""


def as_cached(value: Any) -> tuple[str, str | None]:
    """A value as `<v>` text and its `t=`, as Excel stores a formula's result: `e` an error,
    `b` a boolean, a number untyped, `str` a string (never `s`, the shared-string index)."""
    if isinstance(value, CellError):
        return str(value), "e"
    if isinstance(value, bool):
        return ("1" if value else "0"), "b"
    if isinstance(value, int | float):
        return (str(int(value)) if float(value).is_integer() else repr(float(value))), None
    return str(value), "str"


def put_result(cell: Any, value: Any) -> None:
    """Sets the cell's cached `<v>` right after its `<f>`, the order the schema requires."""
    from lxml import etree

    formula = cell.find(f"{_NAMESPACE}f")
    if formula is None:
        # Filled by the array formula of another cell. A text in the cell itself goes.
        for child in cell.findall(f"{_NAMESPACE}is"):
            cell.remove(child)
    text, kind = value if isinstance(value, tuple) else as_cached(value)
    if kind:
        cell.set("t", kind)
    elif "t" in cell.attrib:
        del cell.attrib["t"]
    stored = cell.find(f"{_NAMESPACE}v")
    if stored is None:
        stored = etree.Element(f"{_NAMESPACE}v")
        if formula is None:
            cell.insert(0, stored)
        else:
            formula.addnext(stored)
    stored.text = text


def _formula_cells(
    path: Path,
) -> tuple[dict[str, list[tuple[int, int, str, str]]], set[str], bool, Limits]:
    """Each sheet's formula cells as (row, column, address, formula), the workbook's defined
    names in lower case, its 1904 calendar flag and what the calculator has to be helped with.
    Read the XML to avoid a second openpyxl load."""
    from lxml import etree
    from openpyxl.utils import range_boundaries

    with zipfile.ZipFile(path) as archive:
        entries = {
            name: archive.read(name)
            for name in archive.namelist()
            if name in ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")
            or name.startswith("xl/worksheets/")
        }
    workbook = etree.fromstring(entries["xl/workbook.xml"])
    names = {(n.get("name") or "").lower() for n in workbook.iter(f"{_NAMESPACE}definedName")}
    found: dict[str, list[tuple[int, int, str, str]]] = {}
    arrays: dict[Cell, Array] = {}
    uncertain_array_totals: set[Cell] = set()
    for sheet, part in sheet_parts(entries).items():
        if part not in entries:
            continue
        for cell in etree.fromstring(entries[part]).iter(f"{_NAMESPACE}c"):
            formula = cell.find(f"{_NAMESPACE}f")
            if formula is not None:
                address = cell.get("r", "")
                row, col = _split(address)
                found.setdefault(sheet, []).append((row, col, address, formula.text or ""))
                if formula.get("t") == "array":
                    # Single-result array formulas (ref="E1") still perform
                    # array calculations even though they have no spill area.
                    if unverified_array_aggregate(formula.text or ""):
                        uncertain_array_totals.add((sheet, row, col))
                    if ":" in formula.get("ref", ""):
                        left, top, right, bottom = range_boundaries(formula.get("ref"))
                        area = (int(left or 0), int(top or 0), int(right or 0), int(bottom or 0))
                        arrays[sheet, row, col] = Array(area, cell.get("cm") is not None)
    props = workbook.find(f"{_NAMESPACE}workbookPr")
    rules = workbook.find(f"{_NAMESPACE}calcPr")
    limits = Limits(
        path,
        arrays,
        rules is not None and rules.get("fullPrecision") in ("0", "false"),
        # Only then the workbook is opened to see what a filter hides. A name can hold the
        # function too.
        any(b"SUBTOTAL" in data.upper() for data in entries.values())
        and any(_HIDDEN_ROW.search(data) for data in entries.values()),
        unsure=uncertain_array_totals,
    )
    return found, names, props is not None and props.get("date1904") in ("1", "true"), limits


def _names_excel_knows(formula: str, defined: set[str]) -> bool:
    """Whether every function and name in `formula` is one Excel has: a `#NAME?` from such a
    formula is the engine's gap, not the formula's mistake. A function added to Excel after
    2010 is stored with the `_xlfn.` prefix, so the prefix is enough to know it."""
    from openpyxl.formula import Tokenizer
    from openpyxl.utils.formulas import FORMULAE

    if not formula:
        return False
    try:
        tokens = Tokenizer("=" + formula).items
    except ValueError:
        return False
    for token in tokens:
        if token.type == "FUNC" and token.subtype == "OPEN":
            name = token.value[:-1].upper()
            if not (name in FORMULAE or name.startswith(("_XLFN.", "_XLWS."))):
                return False
        elif token.type == "OPERAND" and token.subtype == "RANGE":
            value = token.value
            if "[" in value or _REFERENCE.match(value):
                continue
            if value.rsplit("!", 1)[-1].lower() not in defined:
                return False
    return True


def _split(address: str) -> tuple[int, int]:
    from openpyxl.utils.cell import column_index_from_string, coordinate_from_string

    letters, row = coordinate_from_string(address)
    return row, column_index_from_string(letters)


# IronCalc takes a stored text for the shown one, so `_x000D_` counts as seven characters and a
# result can't be told from a formula's own literal. A character XML can't hold stands in its copy
# as one of a private range.
_PRIVATE = 0x10FF00
_CONTROL = {code: chr(_PRIVATE + code) for code in range(32) if code not in (9, 10)}
_ESCAPE = re.compile(rb"_x[0-9A-Fa-f]{4}_")
_TEXT = re.compile(r"(<(?:\w+:)?t(?:\s[^>]*)?>)([^<]*_x[^<]*)(?=</)")


def _with_shown_texts(part: bytes) -> bytes:
    from xml.sax.saxutils import escape, unescape

    from coscribe_xlsx import shown_text

    def shown(found: re.Match[str]) -> str:
        return found[1] + escape(shown_text(unescape(found[2])).translate(_CONTROL))

    return _TEXT.sub(shown, part.decode("utf-8")).encode("utf-8")


def _stored_result(value: Any) -> Any:
    from coscribe_xlsx import stored_text

    if not isinstance(value, str) or isinstance(value, CellError):
        return value
    codes = {_PRIVATE + code: f"_x{code:04X}_" for code in _CONTROL}
    return stored_text(value).translate(codes)


@contextmanager
def _engine_readable(path: Path, changed: dict[str, bytes]) -> Iterator[Path]:
    """`path`, or a copy IronCalc can open. openpyxl writes a sheet's comments part with an
    absolute target (`/xl/comments/comment1.xml`) that IronCalc joins onto the sheet's folder
    and then fails to find ("Zip Error"), so every workbook with a note got no values. And it
    knows no escapes in texts. `changed` holds parts that differ for the calculation. Only the
    copy is changed; the values are written into the real file."""
    with zipfile.ZipFile(path) as archive:
        rels = [
            n for n in archive.namelist() if re.fullmatch(r"xl/worksheets/_rels/[^/]+\.rels", n)
        ]
        absolute = [n for n in rels if b'Target="/xl/' in archive.read(n)]
        escaped = {
            name
            for name in archive.namelist()
            if re.fullmatch(r"xl/(?:sharedStrings|worksheets/[^/]+)\.xml", name, re.IGNORECASE)
            and _ESCAPE.search(archive.read(name))
        }
        if not absolute and not escaped and not changed:
            yield path
            return
        with tempfile.TemporaryDirectory(prefix="coscribe_calc_") as folder:
            copy = Path(folder) / path.name
            with zipfile.ZipFile(copy, "w", zipfile.ZIP_DEFLATED) as out:
                for info in archive.infolist():
                    data = changed.get(info.filename) or archive.read(info.filename)
                    if info.filename in absolute:
                        data = data.replace(b'Target="/xl/', b'Target="../')
                    if info.filename in escaped:
                        data = _with_shown_texts(data)
                    out.writestr(info, data)
            yield copy


def _parts_with(path: Path, texts: dict[Cell, str], limits: Limits) -> dict[str, bytes]:
    """The sheets with other formulas for some cells, and dynamic array formulas marked as such,
    which a rebuild of the workbook loses."""
    from lxml import etree

    dynamic = {cell for cell, array in limits.arrays.items() if array.dynamic}
    changed: dict[str, bytes] = {}
    if not texts and not dynamic:
        return changed
    with zipfile.ZipFile(path) as archive:
        parts = sheet_parts({name: archive.read(name) for name in _WORKBOOK})
        for sheet in {cell[0] for cell in (*texts, *dynamic)}:
            root = etree.fromstring(archive.read(parts[sheet]))
            for address, node in located_cells(root):
                cell = (sheet, *_split(address))
                formula = node.find(f"{_NAMESPACE}f")
                if cell in dynamic:
                    node.set("cm", "1")
                if formula is None:
                    continue
                if texts and formula.get("t") == "shared":
                    # The cells that repeat a formula need their own once the first one differs.
                    formula.attrib.clear()
                    formula.text = str(limits.book[sheet][address].value).removeprefix("=")
                if cell in texts:
                    formula.text = texts[cell]
            changed[parts[sheet]] = etree.tostring(root, encoding="UTF-8")
    return changed


def _totals_disagree(path: Path) -> bool:
    """Whether a total saved in the workbook contradicts that a filter hides every hidden row in
    its range. A total over a result that is itself out of date shows nothing."""
    _, _, _, limits = _formula_cells(path)
    totals = limits.rewritten_totals()
    if not totals:
        return False
    computed = evaluate(path)[0]
    saved = _saved_results(path)

    def differs(cell: Cell) -> bool:
        value = computed.get(cell[0], {}).get(_address(cell))
        before = saved.get(cell)
        if value is None or before is None:
            return False
        if isinstance(value, int | float) and not isinstance(value, bool):
            try:
                held = float(before)
            except ValueError:
                return True
            # Only fractions differ by the order of adding. A small row must show in a large total.
            whole = float(value).is_integer() and held.is_integer()
            if whole:
                return bool(value != held)
            return not math.isclose(value, held, rel_tol=1e-12, abs_tol=1e-9)
        return as_cached(value)[0] != before

    outdated = Reached(cell for cell in saved.keys() - totals.keys() if differs(cell))
    return any(
        differs(cell) and not limits.reads_any(cell, totals[cell], outdated) for cell in totals
    )


def _saved_results(path: Path) -> dict[Cell, str]:
    from lxml import etree

    saved = {}
    with zipfile.ZipFile(path) as archive:
        parts = sheet_parts({name: archive.read(name) for name in _WORKBOOK})
        for sheet, part in parts.items():
            if part not in archive.namelist():
                continue
            for address, node in located_cells(etree.fromstring(archive.read(part))):
                value = node.findtext(f"{_NAMESPACE}v")
                if value and node.find(f"{_NAMESPACE}f") is not None:
                    saved[sheet, *_split(address)] = value
    return saved


def _filled(model: Any, index: int, cells: Iterable[Cell]) -> dict[str, Any]:
    import ironcalc

    results = {}
    for cell in cells:
        value = model.get_cell_value(index, *cell[1:])
        if model.get_cell_type(index, *cell[1:]) == ironcalc.CellType.ErrorValue:
            value = CellError(value)
        results[_address(cell)] = _stored_result(value)
    return results


def evaluate(
    path: Path, dynamic: set[Cell] | None = None, original: Path | None = None
) -> tuple[dict[str, dict[str, Any]], list[str], str | None]:
    """`{sheet: {address: value}}` for every formula cell the engine could compute and the cells
    an array formula fills, the formulas it could not (`Sheet!A1`), or no values and why.
    `dynamic` names the array formulas that had no fixed size before the workbook was rebuilt.
    `original` is the workbook before the edit, whose saved totals can show hidden rows that no
    filter hides."""
    import ironcalc

    try:
        cells, defined, date1904, limits = _formula_cells(path)
        for cell in (dynamic or set()) & limits.arrays.keys():
            limits.arrays[cell].dynamic = True
        calendar = None
        if date1904 and cells:
            from coscribe_xlsx import open_workbook

            # IronCalc uses the 1900 calendar. Follow inputs because even a
            # plain number can depend on a date function on another sheet.
            calendar = Precedents(open_workbook(path), {}, {})
        totals = limits.rewritten_totals()
        if totals and original is not None and _totals_disagree(original):
            limits.unsure.update(totals)
        limits.rewrite_conditions(totals, (f for group in cells.values() for _, _, _, f in group))
        changed = _parts_with(path, totals, limits)
        with _engine_readable(path, changed) as readable:
            model = ironcalc.load_from_xlsx(str(readable), "en", "UTC")
        model.evaluate()
    except (
        ironcalc.WorkbookError,
        zipfile.BadZipFile,
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        Unsupported,
    ) as exc:
        return {}, [], f"the formula engine could not read this workbook: {exc}"
    sheets = [s["name"] for s in model.get_worksheets_properties()]

    def value_at(cell: Cell) -> Any:
        if cell[0] not in sheets:
            return None
        return model.get_cell_value(sheets.index(cell[0]), *cell[1:])

    doubtful = limits.settle(value_at)
    values: dict[str, dict[str, Any]] = {}
    unchecked: list[str] = []
    problem = None
    for sheet, formulas in cells.items():
        if sheet not in sheets:
            continue
        index = sheets.index(sheet)
        for row, col, address, formula in formulas:
            if calendar and not calendar.epoch_independent(calendar.book[sheet][address]):
                unchecked.append(f"{sheet}!{address}")
                problem = "The built-in calculator cannot verify these inputs on the 1904 calendar."
                continue
            if (sheet, row, col) in doubtful:
                unchecked.append(f"{sheet}!{address}")
                continue
            value = model.get_cell_value(index, row, col)
            if model.get_cell_type(index, row, col) == ironcalc.CellType.ErrorValue:
                # IronCalc also propagates its parse failure to dependents.
                # It cannot distinguish a bad formula from unsupported table syntax.
                if value == "#ERROR!" or (
                    value == "#NAME?" and _names_excel_knows(formula, defined)
                ):
                    unchecked.append(f"{sheet}!{address}")
                    continue
                value = CellError(value)
            values.setdefault(sheet, {})[address] = _stored_result(value)
            if array := limits.arrays.get((sheet, row, col)):
                values[sheet].update(_filled(model, index, array.cells(sheet)))
    return values, unchecked, problem


def _address(cell: Cell) -> str:
    from openpyxl.utils import get_column_letter

    return f"{get_column_letter(cell[2])}{cell[1]}"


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


def report_errors(
    values: dict[str, dict[str, Any]], total: int, before: Fields | None
) -> dict[str, Any]:
    """What `recalculate` returns for these results: only errors the file did not have before."""
    errors: dict[str, list[str]] = {}
    for sheet, cells in values.items():
        for address, value in cells.items():
            if isinstance(value, CellError):
                if before and before.get((sheet, "recalculated", address)) == ("e", value):
                    continue
                errors.setdefault(str(value), []).append(f"{sheet}!{address}")
    total_errors = sum(len(where) for where in errors.values())
    return {
        "status": "errors_found" if total_errors else "success",
        "total_formulas": total,
        "total_errors": total_errors,
        "error_locations": {code: where[:_ERRORS_LISTED] for code, where in errors.items()},
    }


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
