"""Which saved formula results have enough evidence to accept a staged edit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .affected import Cell, References
from .calc import NO_PREDICTIONS
from .compare import Fields, snapshot


def require_checked(recalc: dict[str, Any]) -> None:
    # The chart pass can only see its own first missing value. Report the
    # underlying unchecked cells before it reads stale or missing caches.
    if missing := recalc.get("unchecked"):
        raise ValueError(
            "Formula value unverified at " + ", ".join(missing["cells"]) + ". " + missing["why"]
        )


def verified_fields(
    candidate: Path | bytes,
    workbook: Any,
    before: Fields,
    recalc: dict[str, Any],
    *,
    recalculated: set[Cell] | None = None,
    expanded: dict[Cell, str] | None = None,
) -> Fields:
    from openpyxl.utils.cell import coordinate_to_tuple

    require_checked(recalc)
    after = snapshot(candidate, workbook)
    references = References(workbook)
    unknown = []
    unresolved_names = []
    for key, value in after.items():
        sheet, kind, address = key
        if kind != "cell" or value[0] != "f":
            continue
        cache = (sheet, "recalculated", address)
        text = value[1] if isinstance(value[1], str) else value[1].get("text") or ""
        text = text.removeprefix("=")
        cell = (sheet, *coordinate_to_tuple(address))
        if cache not in after or recalc["status"] == "skipped":
            unknown.append(f"{sheet}!{address}")
        elif expanded and cell in expanded and expanded[cell] != text:
            unknown.append(f"{sheet}!{address}")
        # A rebuild cannot prove a shortened SUMIF was expanded, or that an
        # INDEX endpoint was untouched. IFERROR can hide either mistake.
        elif (
            not (expanded and cell in expanded)
            and references.calculation_text(text, cell) != text
            and (
                recalculated is None
                or cell in recalculated
                or before.get(key) != value
                or before.get(cache) != after[cache]
            )
        ):
            unknown.append(f"{sheet}!{address}")
        # A formerly usable value cannot prove a name is missing in Excel, and
        # the calculator cannot vouch for a saved value it failed to compute.
        elif (
            after[cache] == ("e", "#NAME?")
            and before.get(cache, ("e",))[0] in ("n", "str", "b")
            and before.get(key) == value
        ):
            unresolved_names.append(f"{sheet}!{address}")
    if unknown:
        raise ValueError(
            "Formula value unverified at " + ", ".join(unknown[:12]) + f". {NO_PREDICTIONS}"
        )
    if unresolved_names:
        raise ValueError(
            "Formula value unverified at "
            + ", ".join(sorted(unresolved_names)[:12])
            + ". The built-in calculator returned #NAME? for an unchanged formula with "
            "a previously saved value. The original workbook was not changed. " + NO_PREDICTIONS
        )
    return after
