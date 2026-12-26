"""Writing a workbook from block and object operations: execute, guard, recalculate, check.

openpyxl saves the workbook. IronCalc then writes the computed values for viewers and checks
(decisions 0011 and 0012). No other program rewrites the user's file."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import tempfile
import zipfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any

from coscribe_xlsx import full_calc_on_load, snapshot, write_in_schema_order
from coscribe_xlsx.columns import explicit_width_starts
from coscribe_xlsx.parts import sheet_parts

from ..._document_commit import CommitFiles, publish_copy, reserve_files
from ..._file_locks import write_atomically
from .affected import Unsupported
from .blocks import Block, parse_blocks, parse_ops
from .calc import recalculate
from .chart_values import fill_chart_values
from .column_layout import (
    restore_inherited_widths,
    widen_after_recalc,
    widen_for_values,
    widen_in_file,
)
from .engine_objects import apply_ops, refresh_chart_caches
from .engine_openpyxl import conflicts, write_block
from .findings import Written, check
from .form_controls import SheetControls, carry, plan, put
from .guard import (
    SPARKLINES,
    WorkbookEdit,
    carry_sparklines,
    copy_path,
    inventory,
    load_watching,
    losses,
)
from .object_patch import ObjectPatch, refuse_locked_structure
from .original import Original, put_numbers, rounded_numbers
from .overview import sheet_layout
from .patch import CellPatch
from .sheet_names import Sheets, refuse_built_addresses, rename, settle, tables_on, users_of
from .table_headings import follow_headings

_RESULTS_LISTED = 40
_SHEET_LIST = ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")
logger = logging.getLogger(__name__)


def _open(
    path: Path, edit: WorkbookEdit | None, source: Path | None = None
) -> tuple[Any, list[str], Written, str | None]:
    """`source` is the file to read when sheets were renamed in a copy of `path`."""
    from openpyxl import Workbook

    written = Written()
    # The presence of a destination is decided before rendering. A concurrent
    # creation must never turn this request into a replacement.
    if not edit and (path.suffix.lower() == ".xlsx" or not path.exists()):
        workbook = Workbook()
        for sheet in list(workbook.worksheets):
            workbook.remove(sheet)
        return workbook, [], written, None
    base = edit.evidence["base"] if edit else CommitFiles({}, path).snapshot()
    if base["target"] is None:
        raise ValueError("Document revision conflict. The workbook disappeared.")
    path = written.before = source or path
    workbook, dropped = load_watching(path)
    for sheet in workbook.worksheets:
        restore_inherited_widths(path, sheet)
    if edit:
        edit.scope.before = snapshot(path, workbook)
        edit.original = Original(path, workbook)
    written.sheets_with_content = {
        sheet.title
        for sheet in workbook.worksheets
        if any(cell.value is not None for row in sheet.iter_rows() for cell in row)
    }
    return workbook, dropped, written, base["target"]


def link_pivot_records(workbook: Any) -> None:
    """Give every pivot cache its own rows. openpyxl links a cache before numbering its records,
    so without this each cache after the first points at the first one's rows."""
    from openpyxl.pivot.cache import CacheDefinition

    kind: Any = CacheDefinition

    def numbered(cache: Any, archive: Any, manifest: Any) -> None:
        if cache.records is not None:
            cache.records._id = cache._id
        kind._write_rels(cache, archive, manifest)

    for sheet in workbook.worksheets:
        for report in sheet._pivots:
            report.cache._write_rels = partial(numbered, report.cache)


def _empty_text_to_keep(workbook: Any, edit: WorkbookEdit | None) -> tuple[Any, ...]:
    # The receipt distinguishes a user-provided empty string from a blank, but
    # only an untouched original value belongs to this preservation step.
    if edit is None:
        return ()
    return tuple(
        cell
        for sheet in workbook.worksheets
        for cell in sheet._cells.values()
        if cell.data_type == "s"
        and type(cell.value) is str
        and cell.value == ""
        and (field := (sheet.title, "cell", cell.coordinate)) not in edit.scope.requested
        and edit.scope.before.get(field) == ("s", "")
    )


def _save(workbook: Any, path: Path, *, empty_text: tuple[Any, ...] = ()) -> Path:
    from openpyxl.cell.rich_text import CellRichText

    on_load: bool | None = True
    if any(sheet._pivots for sheet in workbook.worksheets):
        # openpyxl defaults an omitted flag to True. A one-time PivotTable
        # refresh must not opt the workbook into calculation on every open.
        from lxml import etree

        with zipfile.ZipFile(path) as archive:
            on_load = full_calc_on_load(etree.fromstring(archive.read("xl/workbook.xml")))
    elif workbook.calculation is None:
        from openpyxl.workbook.properties import CalcProperties

        workbook.calculation = CalcProperties()
    if workbook.calculation is not None:
        workbook.calculation.fullCalcOnLoad = on_load
    write_in_schema_order()
    refresh_chart_caches(workbook)
    link_pivot_records(workbook)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary(path)
    wrapped = []
    linked: list[Any] = []
    try:
        for cell in empty_text:
            # Do not mask a value changed in preparing the save.
            if cell.data_type == "s" and type(cell.value) is str and cell.value == "":
                value = CellRichText([""])
                cell.value = value
                wrapped.append((cell, value))
        for sheet in workbook.worksheets:
            for cell in sheet._cells.values():
                # openpyxl leaves out a cell without a value or a look, and its link with it.
                if cell.hyperlink and cell._value is None and not (cell.has_style or cell.comment):
                    cell._value = ""
                    linked.append(cell)
        workbook.save(str(temporary))
        return temporary
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    finally:
        for cell in linked:
            cell._value = None
        for cell, value in wrapped:
            if cell.value is value:
                cell.value = ""


def _temporary(path: Path) -> Path:
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".coscribe-", suffix=path.suffix)
    os.close(fd)
    return Path(name)


def _edit(path: Path, action: str) -> WorkbookEdit | None:
    return WorkbookEdit(path, action) if path.suffix.lower() == ".xlsx" and path.is_file() else None


def _controls(path: Path) -> tuple[dict[str, SheetControls], list[str]]:
    if not path.exists():
        return {}, []
    with zipfile.ZipFile(path) as archive:
        return carry({name: archive.read(name) for name in archive.namelist()})


def _put_features(
    temporary: Path,
    workbook: Any,
    controls: dict[str, SheetControls],
    sparkline_source: Path | None,
    edit: WorkbookEdit | None,
) -> bool:
    """Put features openpyxl did not write back in one pass. Report retained sparklines."""
    kept = {name: c for name, c in controls.items() if name in workbook.sheetnames and c.boxes}
    numbers = rounded_numbers(workbook)
    if not (kept or any(numbers.values())) and sparkline_source is None and edit is None:
        return False
    with zipfile.ZipFile(temporary) as archive:
        infos = archive.infolist()
        entries = {info.filename: archive.read(info.filename) for info in infos}
    if edit:
        written = {(s, at) for s, kind, at in edit.scope.requested if kind == "cell"}
        for name, exact in edit.original.numbers(workbook, written).items():
            numbers.setdefault(name, {}).update(exact)
    put_numbers(entries, numbers)
    for name, sheet_controls in kept.items():
        if edit and not sheet_controls.planned:
            edit.original.controls(name, entries, name)
        else:
            put(entries, name, sheet_controls)
    restored = sparkline_source is not None and carry_sparklines(sparkline_source, entries)
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
        for info in infos:
            archive.writestr(info, entries.pop(info.filename))
        for name, data in entries.items():
            archive.writestr(name, data)
    return restored


def _is_formula(cell: Any) -> bool:
    """By the cell's type, not its text: a `text: true` cell may read `=001` and is no formula."""
    return bool(cell.data_type == "f")


def _formula_cells(workbook: Any, written: Written) -> dict[str, list[str]]:
    return {
        name: [c for c, _ in cells if _is_formula(workbook[name][c])]
        for name, cells in written.cells.items()
        if name in workbook.sheetnames
    }


def _widen(target: Path, formulas: dict[str, list[str]]) -> None:
    """Columns wide enough for the computed numbers, which exist only once the values are in the
    file; only its `<cols>` are patched, so the values stay."""
    for name, cells in formulas.items():
        widen_after_recalc(target, name, cells)


def _results(workbook: Any, values: Any, written: Written) -> dict[str, Any]:
    """Show the saved layout of a small edit alongside the computed values."""
    listed: dict[str, Any] = {}
    layouts: dict[str, str] = {}
    total = 0
    for name, cells in written.cells.items():
        if name not in workbook.sheetnames:
            continue
        sheet = workbook[name]
        # sheet_layout walks a rectangle, which can be huge even for a sparse sheet.
        if len(layouts) < 3 and len(cells) <= _RESULTS_LISTED and hasattr(sheet, "iter_cols"):
            if sheet.max_row * sheet.max_column <= 4096:
                layouts[name] = sheet_layout(sheet, after_write=True)
        for coordinate, _ in cells:
            if _is_formula(sheet[coordinate]):
                total += 1
                if len(listed) < _RESULTS_LISTED:
                    listed[f"{name}!{coordinate}"] = values[name][coordinate].value
    return {
        "formula_results": listed,
        "formulas_not_listed": total - len(listed),
        "saved_layout": layouts,
    }


def recalculate_workbook(path: Path) -> dict[str, Any]:
    """The standalone tool has no requested cells. Only the derived caches may change."""
    from coscribe_xlsx import open_workbook

    edit = _edit(path, "RecalculateSpreadsheet")
    if edit is None:
        return recalculate(path, original=path)
    workbook, _ = load_watching(path)
    edit.scope.before = snapshot(path, workbook)
    temporary = _temporary(path)
    try:
        shutil.copyfile(path, temporary)
        result = recalculate(temporary, original=path)
        if result["status"] == "skipped":
            return result
        edit.require_checked(result)
        saved = open_workbook(temporary)
        fill_chart_values(temporary, saved, open_workbook(temporary, data_only=True))
        edit.verify(temporary, saved, result)
        if edit.scope.lost:
            raise ValueError("Excel save refused, it would lose " + ", ".join(edit.scope.lost))
        return {**result, **edit.commit(edit.files)}
    finally:
        temporary.unlink(missing_ok=True)


def _publish_new(
    path: Path, target: Path, temporary: Path, base: str | None, edit: WorkbookEdit | None
) -> dict[str, Any]:
    with temporary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if edit and digest != edit.checked.hex():
        raise ValueError("Document revision conflict. The checked workbook changed.")

    with reserve_files(path, target):
        if base is None:
            write_atomically(target, temporary.replace, create_only=True)
        else:
            try:
                publish_copy(path, target, temporary, base, digest)
            except FileExistsError as exc:
                raise ValueError(
                    f"Document revision conflict. {target.name} was created while saving. "
                    "Read it again."
                ) from exc
    changes = (
        edit.changes
        if edit
        else {
            "requested": [f"create workbook {target.name}"],
            "allowed_consequences": [],
            "collateral": [],
        }
    )
    return {**changes, "output_sha256": digest, **({"source_sha256": base} if base else {})}


def _finish(
    path: Path,
    workbook: Any,
    dropped: list[str],
    written: Written,
    sheets: Sheets,
    removed: Counter[str] | None = None,
    controls: tuple[dict[str, SheetControls], list[str]] | None = None,
    *,
    base: str | None,
    cell_edit: bool = False,
    edit: WorkbookEdit | None = None,
) -> dict[str, Any]:
    from coscribe_xlsx import open_workbook

    existed = base is not None
    before = inventory(path) if existed else None
    empty_text = _empty_text_to_keep(workbook, edit)
    temporary = (
        _save(workbook, path, empty_text=empty_text) if empty_text else _save(workbook, path)
    )
    try:
        carried, refused = controls if controls is not None else _controls(path)
        if edit:
            edit.scope.controls(name for name, found in carried.items() if found.planned)
        # The openpyxl warning still goes to the guard, so the original is never replaced.
        source = path if cell_edit and dropped == [SPARKLINES] else None
        restored = _put_features(temporary, workbook, carried, source, edit)
        if sheets.moved:
            _refuse_used(temporary, sheets)
        lost = (
            []
            if before is None
            else losses(before, inventory(temporary), dropped, bool(sheets.deleted), removed)
        )
        # Checkboxes added to another sheet would hide, in the part count, the controls this
        # file could not carry; those are named here so the original is still kept.
        if refused and not any("form controls" in item for item in lost):
            lost.append(f"form controls on {', '.join(refused)}")
        recalc = recalculate(
            temporary,
            before=edit.scope.before if edit else None,
            original=path if existed else None,
        )
        if edit:
            edit.require_checked(recalc)
        if recalc.get("status") != "skipped":
            _widen(temporary, _formula_cells(workbook, written))
        saved = open_workbook(str(temporary))
        values = open_workbook(str(temporary), data_only=True)
        if edit:
            fill_chart_values(temporary, saved, values)
            edit.original.charts(temporary, workbook, edit.scope.charts)
            edit.verify(temporary, saved, recalc)
            # openpyxl's own warnings already name the extensions it dropped.
            named = bool(dropped) or any(item.startswith("sheet extensions") for item in lost)
            lost += [
                item for item in edit.scope.lost if not (named and item.startswith("extension "))
            ]
        target = copy_path(path) if existed and lost else path
        report = _report(target, path, lost, restored, recalc, saved, values, written, temporary)
        if not existed or target != path:
            report["receipt"] = _publish_new(path, target, temporary, base, edit)
        elif edit:
            report.update(edit.commit(edit.files))
        else:
            write_atomically(target, lambda stage: temporary.replace(stage))
        return report
    finally:
        temporary.unlink(missing_ok=True)


def _report(
    target: Path,
    path: Path,
    lost: list[str],
    restored: bool,
    recalc: dict[str, Any],
    saved: Any,
    values: Any,
    written: Written,
    temporary: Path,
) -> dict[str, Any]:
    report = {
        "path": str(target),
        "saved_as_copy": target != path,
        "lost_if_saved_over_original": lost,
        **(
            {
                "retained_in_copy": [SPARKLINES],
                "lost_in_copy": [item for item in lost if not item.startswith(SPARKLINES)],
            }
            if restored
            else {}
        ),
        "recalc": recalc,
        **_results(saved, values, written),
        **check(saved, values, temporary, written),
    }
    return report


def _new_columns_like_left(workbook: Any, blocks: list[Block]) -> dict[str, set[int]]:
    """Find new, single columns styled after their neighbour before conflicts creates cells."""
    candidates: dict[str, set[int]] = {}
    for block in blocks:
        if (
            block.sheet in workbook.sheetnames
            and block.like == (block.row, block.col - 1)
            and all(len(row) == 1 for row in block.cells)
        ):
            candidates.setdefault(block.sheet, set()).add(block.col)
    for name, columns in candidates.items():
        # _open's first row scan can materialise empty cells in a gap.
        columns.difference_update(
            cell.column
            for cell in workbook[name]._cells.values()
            if cell.value is not None or cell.has_style or cell.comment or cell.hyperlink
        )
    return candidates


def _fit(workbook: Any, path: Path, written: Written, like_left: dict[str, set[int]]) -> None:
    """Widen only the columns just written to, so a user's own layout stays as it was."""
    for name, cells in written.cells.items():
        sheet = workbook[name]
        starts = explicit_width_starts(path, name) if path.exists() else set()
        widen_for_values(sheet, None, [sheet[c] for c, _ in cells], starts, like_left.get(name))


def _patch(path: Path, workbook: Any, blocks: list[Block], edit: WorkbookEdit) -> CellPatch | None:
    try:
        return CellPatch(path, workbook, blocks, edit.scope.before)
    except Unsupported as reason:
        logger.info("Rebuilding %s for %s", path.name, reason)
        return None


def _finish_patch(
    path: Path,
    workbook: Any,
    written: Written,
    patch: CellPatch,
    edit: WorkbookEdit,
    like_left: dict[str, set[int]],
) -> dict[str, Any] | None:
    """Save changed cells without rebuilding the workbook, or None when that is not certain."""
    from coscribe_xlsx import open_workbook

    temporary = _temporary(path)
    try:
        try:
            patch.bind()
            # CellPatch evaluates these texts on a copy. The sheet must retain the
            # original formula, including when a shared formula is split.
            expanded = {}
            for cell in patch.affected:
                text = patch.texts[cell]
                calculation = patch.references.calculation_text(text, cell)
                if calculation is not None and calculation != text:
                    expanded[cell] = text
                    patch.texts[cell] = calculation
            recalc = patch.save(temporary)
            for name, cells in written.cells.items():
                sheet = workbook[name]
                starts = explicit_width_starts(path, name)
                widen_in_file(
                    temporary, sheet, [sheet[c] for c, _ in cells], starts, like_left.get(name)
                )
            _widen(temporary, _formula_cells(workbook, written))
            saved = open_workbook(str(temporary))
            values = open_workbook(str(temporary), data_only=True)
            edit.verify(temporary, saved, recalc, recalculated=patch.affected, expanded=expanded)
            if edit.scope.lost:
                raise Unsupported("a change nobody asked for")
        except (Unsupported, ValueError) as reason:
            # The rebuild has all the same checks, so the edit is only refused if they fail too.
            logger.info("Rebuilding %s for %s", path.name, reason)
            return None
        report = _report(path, path, [], False, recalc, saved, values, written, temporary)
        return {**report, **edit.commit(edit.files)}
    finally:
        temporary.unlink(missing_ok=True)


def _patch_objects(
    path: Path,
    workbook: Any,
    ops: list[dict[str, Any]],
    charts: dict[str, list[Any]],
    written: Written,
    edit: WorkbookEdit,
) -> dict[str, Any] | None:
    """Save sheets, charts and settings without rebuilding the workbook, or None when that is not
    certain."""
    from coscribe_xlsx import open_workbook

    temporary = _temporary(path)
    try:
        try:
            patch = ObjectPatch(path, workbook, charts, edit.scope.before)
            patch.apply(ops)
            recalc = patch.write(temporary)
            saved = open_workbook(str(temporary))
            values = open_workbook(str(temporary), data_only=True)
            patch.fill_new_charts(temporary, saved, values)
            edit.verify(temporary, saved, recalc, recalculated=set())
            if edit.scope.lost:
                raise Unsupported("a change nobody asked for")
        except (Unsupported, ValueError) as reason:
            # The rebuild has all the same checks, so the edit is only refused if they fail too.
            logger.info("Rebuilding %s for %s", path.name, reason)
            return None
        report = _report(path, path, [], False, recalc, saved, values, written, temporary)
        return {**report, **edit.commit(edit.files)}
    finally:
        temporary.unlink(missing_ok=True)


def _array_values(workbook: Any) -> dict[tuple[str, str], dict[str, Any]]:
    """What each range filled by one array formula holds, by sheet and range."""
    from openpyxl.worksheet.formula import ArrayFormula

    found: dict[tuple[str, str], dict[str, Any]] = {}
    for sheet in workbook.worksheets:
        for cell in list(sheet._cells.values()):
            if isinstance(cell.value, ArrayFormula) and ":" in cell.value.ref:
                rows = sheet[cell.value.ref]
                found[sheet.title, cell.value.ref] = {
                    c.coordinate: c.value for row in rows for c in row
                }
    return found


def _refuse_part_of_an_array(
    workbook: Any, arrays: dict[tuple[str, str], dict[str, Any]], written: Written
) -> None:
    """Excel changes such a range only as a whole: the formula would write over the new value."""
    for (name, area), values in arrays.items():
        touched = {c for c, _ in written.cells.get(name, ())} & values.keys()
        if touched == values.keys():
            continue
        if any(workbook[name][c].value != values[c] for c in touched):
            raise ValueError(
                f"{name}!{area} is filled by one array formula, so part of it cannot be changed. "
                "Change the cells the formula reads, or write all of the range"
            )


def write_cells(
    path: Path, blocks: Any, styles: Any = None, overwrite: bool = False
) -> dict[str, Any]:
    """`WriteCells`: blocks of cells with their styles, then recalculated and checked."""
    parsed = parse_blocks(blocks, styles)
    edit = _edit(path, "WriteCells")
    workbook, dropped, written, base = _open(path, edit)
    if edit:
        edit.scope.cells(parsed)
    new = [b.sheet for b in parsed if b.sheet not in workbook.sheetnames]
    if new and base:
        refuse_locked_structure(_sheet_list(path), f"the sheet {new[0]!r} cannot be added")
    like_left = _new_columns_like_left(workbook, parsed)
    clashing = [] if overwrite else conflicts(workbook, parsed)
    if clashing:
        raise ValueError(
            f"{len(clashing)} cells already hold something else, e.g. {clashing[:5]}; "
            "read them, then write again with overwrite=true if they should be replaced"
        )
    patch = _patch(path, workbook, parsed, edit) if edit else None
    arrays = _array_values(workbook)
    for block in parsed:
        for cell, looked in write_block(workbook, block):
            written.add(block.sheet, cell.coordinate, looked)
    _refuse_part_of_an_array(workbook, arrays, written)
    followed = follow_headings(
        workbook, {name: [c for c, _ in cells] for name, cells in written.cells.items()}
    )
    if edit:
        edit.scope.allowed |= followed
    if patch and edit and not followed:
        if report := _finish_patch(path, workbook, written, patch, edit, like_left):
            return report
    _fit(workbook, path, written, like_left)
    return _finish(
        path, workbook, dropped, written, sheets=Sheets(), base=base, cell_edit=True, edit=edit
    )


def modify_workbook(path: Path, ops: Any) -> dict[str, Any]:
    """`EditSpreadsheet`: sheets, rows and columns, charts, rules, print setup and names."""
    parsed = parse_ops(ops)
    if not path.exists() and not any(op["op"] == "add_sheet" for op in parsed):
        raise ValueError(f"{path.name} does not exist; write cells to it first")
    edit = _edit(path, "EditSpreadsheet")
    for op in parsed if path.exists() else []:
        if op["op"] in ("add_sheet", "rename_sheet", "delete_sheet"):
            what = op["op"].removesuffix("_sheet").removesuffix("e")
            refuse_locked_structure(
                _sheet_list(path), f"the sheet {op.get('sheet') or op['name']!r} cannot be {what}ed"
            )
    sheets = settle(_titles(path), parsed)
    try:
        with _with_new_names(path, sheets) as source:
            report = _modify(path, source, sheets, edit)
    except ValueError as exc:
        raise ValueError(sheets.readable(str(exc))) from None
    if edit and sheets.deleted:
        report["receipt"] = {
            group: [sheets.readable(item) for item in items]
            for group, items in report["receipt"].items()
        }
    return report


def _sheet_list(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in _SHEET_LIST}


def _titles(path: Path) -> list[str]:
    return list(sheet_parts(_sheet_list(path))) if path.exists() else []


@contextmanager
def _with_new_names(path: Path, sheets: Sheets) -> Iterator[Path]:
    """The workbook with its sheets renamed, in a file of our own while there are any."""
    if not sheets.moved:
        yield path
        return
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        entries = {info.filename: archive.read(info) for info in infos}
    gone = [old for old, new in sheets.names.items() if new in sheets.deleted]
    sheets.tables = tables_on(entries, gone)
    rename(entries, sheets.moved)
    with tempfile.TemporaryDirectory(prefix="coscribe_xlsx_") as folder:
        copy = Path(folder) / f"renamed{path.suffix}"
        with zipfile.ZipFile(copy, "w") as archive:
            for info in infos:
                archive.writestr(info, entries[info.filename])
        yield copy


def _refuse_used(candidate: Path, sheets: Sheets) -> None:
    with zipfile.ZipFile(candidate) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    users = users_of(entries, sheets) if sheets.deleted else []
    if users:
        shown = "; ".join(users[:12]) + (f" and {len(users) - 12} more" if len(users) > 12 else "")
        names = ", ".join(repr(name) for name in sheets.deleted.values())
        raise ValueError(
            f"The workbook still uses the sheet to delete ({names}): {shown}. "
            "Change these first (the `name` operation points a name elsewhere), or keep the sheet"
        )
    refuse_built_addresses(entries, sheets)


def _modify(path: Path, source: Path, sheets: Sheets, edit: WorkbookEdit | None) -> dict[str, Any]:
    workbook, dropped, written, base = _open(path, edit, source)
    drawn = _drawn(workbook)
    charts = {sheet.title: list(sheet._charts) for sheet in workbook.worksheets}
    controls, refused = _controls(source)

    def checkboxes(workbook: Any, op: dict[str, Any]) -> None:
        planned = plan(workbook, op)
        if edit:
            edit.scope.checkboxes(op, planned.boxes)
        sheet_controls = controls.setdefault(op["sheet"], SheetControls())
        sheet_controls.planned = True
        again = {(b.col, b.row) for b in planned.boxes}
        names = {(b.col, b.row): b.name for b in sheet_controls.boxes}
        for box in planned.boxes:
            box.name = names.get((box.col, box.row), "")
        sheet_controls.boxes = [
            b for b in sheet_controls.boxes if (b.col, b.row) not in again
        ] + planned.boxes

    apply_ops(workbook, sheets.ops, checkboxes)
    if edit:
        edit.scope.renamed(sheets.moved, sheets.deleted)
        edit.scope.operations(sheets.ops)
    for op in sheets.ops:
        if op.get("sheet") in workbook.sheetnames:
            written.cells.setdefault(op["sheet"], [])
    if edit and not sheets.moved:
        if report := _patch_objects(path, workbook, sheets.ops, charts, written, edit):
            return report
    removed = _undrawn(drawn, workbook)
    return _finish(
        path,
        workbook,
        dropped,
        written,
        sheets,
        removed,
        (controls, refused),
        base=base,
        edit=edit,
    )


def _drawn(workbook: Any) -> dict[str, tuple[int, int]]:
    return {s.title: (len(s._charts), len(s._images)) for s in workbook.worksheets}


def _undrawn(before: dict[str, tuple[int, int]], workbook: Any) -> Counter[str]:
    """The charts a `delete_chart` took out, and the drawing of a sheet left with none: the
    edit removed them, so the file is not short of them."""
    removed: Counter[str] = Counter()
    after = _drawn(workbook)
    for sheet, (charts, images) in before.items():
        if sheet not in after:
            continue
        now_charts, now_images = after[sheet]
        removed["charts"] += max(0, charts - now_charts)
        if charts + images and not now_charts + now_images:
            removed["drawings"] += 1
    return removed
