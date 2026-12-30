"""One verdict for an edited file: was the request carried out, and did the rest survive.

The two questions stay apart. A check the original already met (an old paragraph is still there)
says nothing about the edit, so it counts on the preservation side.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from .preservation import preservation
from .tasks import Task, input_text
from .text_checks import check_facts

# Requirements that ask for something the original has. The preservation score covers most of
# them field by field; these also see a loss inside the edit's own scope.
_KEPT = (
    "template",
    "tables",
    "images",
    "used_range",
    "original_keeps",
    "pictures",
    "pictures_kept",
)


def _original(task: Task) -> Path:
    return next(p for p in task.inputs if p.name == task.expect.original)


def _failed(report: dict[str, Any], checks: tuple[str, ...]) -> list[str]:
    return [key for key in checks if not (report.get(key) or {}).get("ok")]


def split_checks(task: Task, report: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The failed checks of the edit, and those of what had to be kept."""
    edit = _failed(report, ("opens", *task.edit_checks))
    # A real-file task declares every check it makes as part of the edit.
    if not task.broad_scope or not report["opens"]["ok"]:
        return edit, []
    kept = [k for k in _KEPT if k in report and k not in task.edit_checks]
    lost = _failed(report, tuple(kept))
    # A redesign may add words of its own, so nothing else notices a figure it made up.
    if "appearance:*" in (task.expect.may_change or []) and report["inventions"]["count"]:
        lost.append("inventions")
    if "facts" in edit and "missing" in report.get("facts", {}):
        expect, facts = task.expect, report["facts"]
        absent_before = check_facts(input_text(_original(task)), expect.facts, [])["missing"]
        if set(facts["missing"]) - set(absent_before):
            lost.append("facts")
        if not facts["forbidden_present"] and not set(facts["missing"]) & set(absent_before):
            edit.remove("facts")
    if "tracked" in edit and report["tracked"].get("targets_restored"):
        edit.remove("tracked")
        lost.append("tracked")
    return edit, lost


def _untouched(task: Task, result: Path) -> bool:
    """Nothing the scorer reads differs, whether or not the file was saved again."""
    if result.read_bytes() == _original(task).read_bytes():
        return True
    nothing = replace(
        task, expect=replace(task.expect, may_change=[]), edit_checks=(), broad_scope=False
    )
    return preservation(nothing, result)["preservation"]["collateral_changes"] == 0


def verdict(
    task: Task, result: Path | None, edit_failed: list[str], lost: list[str], collateral: int | None
) -> str:
    """`wrong_target` is a failed request with a change outside its scope; `edit_failed` is one
    whose changes stayed inside it. Independent of what the agent said about its file."""
    if result is None or "opens" in edit_failed:
        return "no_usable_file"
    if edit_failed and _untouched(task, result):
        return "unchanged"
    if collateral is None:
        return "unverified"
    damaged = bool(collateral or lost)
    if edit_failed:
        return "wrong_target" if damaged else "edit_failed"
    return "collateral" if damaged else "correct"
