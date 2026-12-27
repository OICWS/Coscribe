"""What the real-Office check calls a problem. Opening files needs Office itself, so that part runs
only by hand, on Windows."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from scripts import office_open_check as check

OPENED: dict[str, Any] = {
    "title": "a.docx",
    "error": "",
    "count": 1,
    "exported": True,
    "stage": "opened",
}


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


def _made(folder: Path) -> None:
    for kind in check.PROCESSES:
        names = (f"{kind}-01.{kind}", f"{kind}-broken.{kind}")
        for name in names:
            (folder / name).write_text(name)
        listed = {name: check._listed(folder / name, "an edit") for name in names}
        (folder / f"{kind}.json").write_text(json.dumps(listed))


class _Office:
    """Stands in for the three programs: refuses the broken files, opens the others."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.opened: list[str] = []
        self.running: list[str] = []
        self.stays_open_after = ""
        self.refusal: dict[str, Any] = {"error": "damaged", "stage": "opening"}
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(check, "_open_one", self.open_one)
        monkeypatch.setattr(check, "_running", lambda: list(self.running))
        monkeypatch.setattr(time, "sleep", lambda seconds: None)

    def open_one(self, path: Path, scratch: Path) -> dict[str, Any]:
        self.opened.append(path.name)
        if path.name == self.stays_open_after:
            self.running.append("WINWORD")
        return {**OPENED, "repaired": False, **(self.refusal if "-broken." in path.name else {})}


def test_a_run_goes_on_after_a_program_stayed_open_and_never_ends_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _made(tmp_path)
    office = _Office(monkeypatch)
    office.stays_open_after = "docx-01.docx"
    with pytest.raises(SystemExit, match="Still open: WINWORD"):
        check.open_all(tmp_path)
    office.running.clear()

    assert check.open_all(tmp_path) == 0
    assert len(office.opened) == len(set(office.opened)) == 6
    assert "6 files, 0 not as they should be" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["xlsx-01.xlsx", "xlsx-broken.xlsx"])
@pytest.mark.parametrize("change", ["gone", "changed"])
def test_a_file_gone_or_changed_stops_the_run_even_with_kept_results(
    name: str, change: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _made(tmp_path)
    office = _Office(monkeypatch)
    assert check.open_all(tmp_path) == 0
    (tmp_path / name).unlink() if change == "gone" else (tmp_path / name).write_text("other")
    with pytest.raises(SystemExit, match=name):
        check.open_all(tmp_path)
    assert len(office.opened) == 6


def test_a_result_of_another_file_with_the_same_name_is_not_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _made(tmp_path)
    office = _Office(monkeypatch)
    assert check.open_all(tmp_path) == 0
    (tmp_path / "docx-01.docx").write_text("made again")
    listed = json.loads((tmp_path / "docx.json").read_text())
    listed["docx-01.docx"] = check._listed(tmp_path / "docx-01.docx", "an edit")
    (tmp_path / "docx.json").write_text(json.dumps(listed))
    assert check.open_all(tmp_path) == 0
    assert office.opened[6:] == ["docx-01.docx"]


@pytest.mark.parametrize(
    ("refusal", "code"),
    [
        ({"error": "damaged", "stage": "opening"}, 0),
        ({"repaired": True}, 0),
        ({"error": "Office is not installed", "stage": "starting"}, 1),
        ({"error": "no answer in 120 seconds", "stage": ""}, 1),
        ({"exported": False}, 1),
        ({}, 1),
    ],
)
def test_a_broken_file_counts_only_when_office_notices_it(
    refusal: dict[str, Any], code: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _made(tmp_path)
    _Office(monkeypatch).refusal = refusal
    assert check.open_all(tmp_path) == code


@pytest.mark.parametrize(
    ("returncode", "written", "problem"),
    [(0, b"%PDF", ""), (1, b"%PDF", "ended with 1"), (0, None, "exported"), (0, b"", "exported")],
)
def test_only_a_page_from_this_run_of_a_script_that_worked_counts(
    returncode: int,
    written: bytes | None,
    problem: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = tmp_path / "a.pdf"
    page.write_bytes(b"an old page")

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        if written is not None:
            page.write_bytes(written)
        said = json.dumps({"title": "a.docx", "count": 1, "error": "", "stage": "opened"})
        return subprocess.CompletedProcess(command, returncode, stdout=said, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    said = check._problem(check._open_one(tmp_path / "a.docx", tmp_path))
    assert problem in said and bool(problem) == bool(said)
