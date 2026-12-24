"""What the real-Office check calls a problem. Opening files needs Office itself, so that part runs
only by hand, on Windows."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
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


def test_a_run_goes_on_after_a_program_stayed_open_and_never_ends_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for kind in check.PROCESSES:
        (tmp_path / f"{kind}.json").write_text(json.dumps({f"{kind}-01.{kind}": "an edit"}))
    opened: list[str] = []
    running: list[str] = []

    def open_one(path: Path, scratch: Path) -> dict[str, Any]:
        opened.append(path.name)
        if path.name == "docx-01.docx" and len(opened) == 1:
            running.append("WINWORD")
        error = "damaged" if "-broken." in path.name else ""
        return {**OPENED, "error": error, "repaired": False}

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(check, "_open_one", open_one)
    monkeypatch.setattr(check, "_running", lambda: list(running))
    monkeypatch.setattr(time, "sleep", lambda seconds: None)

    with pytest.raises(SystemExit, match="Still open: WINWORD"):
        check.open_all(tmp_path)
    running.clear()

    assert check.open_all(tmp_path) == 0
    assert len(opened) == len(set(opened)) == 6
    assert "6 files, 0 not as they should be" in capsys.readouterr().out
