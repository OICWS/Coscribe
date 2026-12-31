"""Copy-only edits of existing, typed Excel input values."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .affected import Cell, Unsupported, address
from .blocks import Block, set_value, split_cell
from .blocks import Cell as Input
from .calculation_proof import Calculation
from .compare import Fields, describe, snapshot
from .copy_proof import verify_parts
from .inspection import MAX_REPLACEMENTS, MAX_TEXT, check_value, input_at, same_value
from .package import EditRefused, Source, StaleRevision, load_source
from .patch import CellPatch
from .reading import Value
from .scope import Scope
from .validation import validate
from .verification import verified_fields


@dataclass(frozen=True)
class CellReplacement:
    sheet: str
    cell: str
    old_value: Value
    new_value: Value


@dataclass(frozen=True)
class EditResult:
    data: bytes
    revision: str
    changed_members: tuple[str, ...]
    receipt: dict[str, list[str]]


def _bind(source: Source, before: Fields, operations: Sequence[CellReplacement]) -> Calculation:
    inputs: dict[Cell, Value] = {}
    remaining = MAX_TEXT
    for op in operations:
        if (
            not isinstance(op, CellReplacement)
            or type(op.cell) is not str
            or type(op.sheet) is not str
        ):
            raise EditRefused("Expected a worksheet, one A1 cell, the old value and a new value.")
        if op.sheet not in source.parts:
            raise EditRefused("Worksheet not found. Use the exact inspected name.")
        try:
            cell: Cell = (op.sheet, *split_cell(op.cell))
        except ValueError as error:
            raise EditRefused("Expected one A1 address within Excel's worksheet bounds.") from error
        at = address(cell)
        if cell in inputs:
            raise EditRefused(f"Duplicate cell target at {op.sheet}!{at}.")
        current = input_at(source, before, op.sheet, at)
        if current.reason:
            raise EditRefused(f"Cannot edit {op.sheet}!{at}. {current.reason}")
        for value in (op.old_value, op.new_value):
            check_value(value)
            if isinstance(value, str):
                remaining -= len(value)
        if remaining < 0:
            raise EditRefused("Supply at most 160,000 characters in one edit.")
        if not same_value(current.value, op.old_value):
            raise StaleRevision(f"Old value mismatch at {op.sheet}!{at}. Inspect the file again.")
        if same_value(current.value, op.new_value):
            raise EditRefused(f"The input value at {op.sheet}!{at} would not change.")
        inputs[cell] = op.new_value
    return Calculation(source, inputs)


def _receipt(before: Fields, after: Fields, plan: Calculation) -> dict[str, list[str]]:
    scope = Scope(before)
    # _bind checked the original XML element even for an unstyled blank without a field.
    scope.requested.update((cell[0], "cell", address(cell)) for cell in plan.inputs)
    report = scope.differences(after, verified_caches=True)
    if report.collateral or report.unverified or report.new_errors:
        raise EditRefused("Collateral changes, unverified caches or new errors in the Excel copy.")
    if report.requested != sorted(map(describe, scope.requested)):
        raise EditRefused("The saved copy did not change exactly the requested cell values.")
    return {
        "requested": report.requested,
        "allowed_consequences": report.allowed_consequences,
        "collateral": [],
    }


def _stage(original: Path, target: Path, plan: Calculation, before: Fields) -> EditResult:
    workbook = plan.source.workbook
    blocks = [
        Block(*where, [[Input(value, text=isinstance(value, str))]])
        for where, value in plan.inputs.items()
    ]
    shared = [sheet for sheet, formulas in plan.source.shared.items() if formulas]
    patch = CellPatch(
        original,
        workbook,
        blocks,
        before,
        preserve_shared=shared,
        ordinary_members=plan.source.ordinary_members,
    )
    for block in blocks:
        set_value(workbook[block.sheet].cell(block.row, block.col), block.cells[0][0])
    patch.bind()
    if patch.looks or patch.added or set(patch.values) != plan.inputs.keys():
        raise EditRefused("The patch would change more than the requested input values.")
    if patch.affected != plan.affected:
        raise EditRefused("Formula dependencies disagree or an unrelated cache is missing.")
    report = patch.save(target)
    data = target.read_bytes()
    saved = load_source(data)
    validate(saved, original=False)
    after = verified_fields(data, saved.workbook, before, report, recalculated=plan.affected)
    members = verify_parts(plan, saved, after)
    receipt = _receipt(before, after, plan)
    return EditResult(data, sha256(data).hexdigest(), members, receipt)


def edit_workbook(data: bytes, revision: str, operations: Sequence[CellReplacement]) -> EditResult:
    """Verify an existing workbook and return new bytes. No rebuild or in-place fallback."""
    if revision != sha256(data).hexdigest():
        raise StaleRevision("The Excel file changed. Inspect it again.")
    if not 1 <= len(operations) <= MAX_REPLACEMENTS:
        raise EditRefused(f"Supply 1 to {MAX_REPLACEMENTS} cell replacements.")
    source = load_source(data, for_edit=True)
    try:
        validate(source, original=True)
        before = snapshot(data, source.workbook)
        plan = _bind(source, before, operations)
        if source.ordinary_members:
            # Recalculation could otherwise hide a stale result at an edited precedent.
            original_plan = Calculation(source, {})
            original_plan.check()
            verify_parts(original_plan, source, before)
        plan.check()
        with TemporaryDirectory(prefix="coscribe_xlsx_") as folder:
            original = Path(folder) / "original.xlsx"
            original.write_bytes(data)
            return _stage(original, Path(folder) / "copy.xlsx", plan, before)
    except EditRefused:
        raise
    except Unsupported as error:
        raise EditRefused(f"Cannot verify this workbook with {error}.") from error
    except Exception as error:
        raise EditRefused("Cannot verify the Excel data, formulas or chart caches.") from error
