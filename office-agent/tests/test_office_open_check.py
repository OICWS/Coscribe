"""What the real-Office check calls a problem. Opening files needs Office itself, so that part runs
only by hand, on Windows."""

from __future__ import annotations

from typing import Any

import pytest

from scripts import office_open_check as check

OPENED: dict[str, Any] = {"title": "a.docx", "error": "", "count": 1, "exported": True}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({}, ""),
        ({"title": "a.docx  [只读] - Word"}, ""),
        ({"title": "a.docx [Read-Only] [Compatibility Mode]"}, ""),
        ({"title": "a.docx  [Repaired]"}, "repair"),
        ({"title": "a.docx  [已修复]"}, "repair"),
        ({"error": "Word found unreadable content"}, "unreadable"),
        ({"count": 0}, "no page"),
        ({"exported": False}, "not exported"),
    ],
)
def test_a_file_that_opens_only_after_a_repair_is_a_problem(
    change: dict[str, Any], problem: str
) -> None:
    found = {**OPENED, **change}
    found["repaired"] = check.is_repaired(found["title"], "a.docx")
    said = check._problem(found)
    assert problem in said and bool(problem) == bool(said)


def test_a_file_named_repaired_is_not_a_repaired_file() -> None:
    assert not check.is_repaired("repaired.docx - Word", "repaired.docx")
