"""Converting through the office program installed on Windows (decision 0012). CI has no Office,
so the PowerShell run is faked here; the scripts themselves are checked by the maintainer on
Windows with Microsoft Office and with WPS."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from coscribe.tools import _office_com, _thumbnail
from coscribe.tools.convert import build_convert_tools


class _FakeOffice:
    """Stands in for PowerShell: records each run and writes the target the environment names."""

    def __init__(self, fail: str = "") -> None:
        self.runs: list[dict[str, Any]] = []
        self.fail = fail

    def __call__(
        self, command: list[str], timeout: float, marker: str, env: dict[str, str] | None = None
    ) -> None:
        assert env is not None
        self.runs.append({"script": command[-1], "env": env, "timeout": timeout})
        if self.fail:
            raise subprocess.CalledProcessError(1, command, b"", self.fail.encode())
        target = Path(env["COSCRIBE_TARGET"])
        if target.suffix == ".pdf":
            from PIL import Image

            Image.new("RGB", (200, 300), "white").save(target)
        else:
            target.write_bytes(b"converted")
        return None


@pytest.fixture
def office(monkeypatch: pytest.MonkeyPatch) -> _FakeOffice:
    fake = _FakeOffice()
    monkeypatch.setattr(_office_com, "run_until_marker", fake)
    monkeypatch.setattr(_office_com, "shutil", type("S", (), {"which": staticmethod(str)}))
    monkeypatch.setattr(_office_com, "_registered", lambda prog_id: prog_id.startswith("K"))
    return fake


def test_no_office_program_is_found_off_windows(tmp_path: Path) -> None:
    assert _office_com.program_for(tmp_path / "a.docx") is None


def test_a_file_name_never_becomes_part_of_the_script(office: _FakeOffice, tmp_path: Path) -> None:
    source = tmp_path / "a'; Remove-Item -Recurse -Force; '.docx"
    source.write_bytes(b"x")

    _office_com.convert(source, tmp_path / "out.pdf", "pdf", 30)

    (run,) = office.runs
    assert "Remove-Item" not in run["script"] and "Remove-Item" in run["env"]["COSCRIBE_SOURCE"]
    assert run["env"]["COSCRIBE_FORMAT"] == "17"


def test_wps_is_used_when_microsoft_office_is_not_installed(
    office: _FakeOffice, tmp_path: Path
) -> None:
    source = tmp_path / "a.pptx"
    source.write_bytes(b"x")

    assert _office_com.convert(source, tmp_path / "a.pdf", "pdf", 30) == "Kwpp.Application"
    assert "New-Object -ComObject 'Kwpp.Application'" in office.runs[0]["script"]


def test_the_program_is_closed_and_hidden_only_when_it_holds_no_file_of_the_users() -> None:
    for kind, count in (
        ("word", "Documents"),
        ("excel", "Workbooks"),
        ("powerpoint", "Presentations"),
    ):
        script = _office_com._OPEN_AND_SAVE[kind]
        assert f"$open = $app.{count}.Count" in script
        assert "if ($open -eq 0) { $app.Quit() }" in script
        assert "Visible = $false" not in script or "if ($open -eq 0) { $app.Visible" in script


def test_convert_uses_the_office_program_and_says_which(
    office: _FakeOffice, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "old.xls").write_bytes(b"x")
    tool, _check, _compare = build_convert_tools(tmp_path, state_dir=None)

    result = tool(path="old.xls", to_format="xlsx")

    assert result["converted_by"] == "Ket.Application" and (tmp_path / "old.xlsx").is_file()
    assert office.runs[0]["env"]["COSCRIBE_FORMAT"] == "51"


def test_without_any_office_program_convert_says_it_needs_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.docx").write_bytes(b"x")
    tool, _check, _compare = build_convert_tools(tmp_path, state_dir=None)

    with pytest.raises(ValueError, match="needs Microsoft Office"):
        tool(path="a.docx", to_format="pdf")


def test_a_failure_in_office_is_reported_with_its_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, office: _FakeOffice
) -> None:
    office.fail = "Exception calling Open: The file is corrupt\nmore detail"
    (tmp_path / "a.docx").write_bytes(b"x")

    with pytest.raises(ValueError, match="KWps.Application could not convert.*corrupt"):
        _office_com.convert(tmp_path / "a.docx", tmp_path / "a.pdf", "pdf", 30)


def test_a_word_file_is_previewed_through_the_office_program(
    office: _FakeOffice, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.docx").write_bytes(b"x")

    name, reason = _thumbnail.render_thumbnail(tmp_path / "a.docx", tmp_path / "state")

    assert reason is None and name is not None and len(office.runs) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell parses the scripts on Windows")
@pytest.mark.parametrize("suffix", [".docx", ".xlsx", ".pptx"])
def test_powershell_parses_each_script(suffix: str, tmp_path: Path) -> None:
    check = (
        "$errors = $null; "
        "[System.Management.Automation.Language.Parser]::ParseInput("
        "$env:COSCRIBE_SCRIPT, [ref]$null, [ref]$errors) | Out-Null; "
        "$errors | ForEach-Object { $_.Message }; exit $errors.Count"
    )
    script = _office_com.script(tmp_path / f"a{suffix}", "Some.Application")

    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", check],
        capture_output=True,
        env={**os.environ, "COSCRIBE_SCRIPT": script},
        timeout=60,
    )

    assert done.returncode == 0, done.stdout.decode(errors="replace")


def test_a_timeout_ends_the_office_program_com_started_for_the_job(
    office: _FakeOffice, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # COM starts the program outside PowerShell's process tree, so killing that tree on a
    # timeout leaves it running hidden with the file open.
    def hang(
        command: list[str], timeout: float, marker: str, env: dict[str, str] | None = None
    ) -> None:
        office.runs.append({"script": command[-1], "env": env, "timeout": timeout})
        raise subprocess.TimeoutExpired(command, timeout)

    def clean(
        command: list[str], timeout: float, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        office.runs.append({"script": command[-1], "env": env, "timeout": timeout})
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(_office_com, "run_until_marker", hang)
    monkeypatch.setattr(_office_com, "run_killable", clean)
    (tmp_path / "a.xlsx").write_bytes(b"x")

    with pytest.raises(ValueError, match="took too long"):
        _office_com.convert(tmp_path / "a.xlsx", tmp_path / "a.pdf", "pdf", 30)

    convert_run, cleanup = office.runs
    assert cleanup["env"]["COSCRIBE_IMAGE"] == "et.exe"
    assert "Embedding" in cleanup["script"] and "$since" in cleanup["script"]
    assert cleanup["env"]["COSCRIBE_SINCE"] <= datetime.now(UTC).isoformat()


def test_a_file_the_program_cannot_open_still_closes_the_program() -> None:
    for script in _office_com._OPEN_AND_SAVE.values():
        opened = script.index(".Open(")
        assert script.rindex("try {", 0, opened) < opened < script.index("} finally { if ($open")


def test_every_office_program_has_its_process_name() -> None:
    assert {p for names in _office_com._PROGRAMS.values() for p in names} == set(
        _office_com._IMAGES
    )


def test_a_word_pdf_is_the_final_text_without_the_comment_pane() -> None:
    script = _office_com._OPEN_AND_SAVE["word"]

    assert "RevisionsFilter.Markup = 0" in script
    assert "ExportAsFixedFormat($env:COSCRIBE_TARGET, 17, $false, 0, 0, 1, 1, 0)" in script
    assert "catch { $doc.SaveAs2($env:COSCRIBE_TARGET, 17) }" in script


def test_each_script_says_when_the_file_is_saved_before_the_program_quits() -> None:
    for script in _office_com._OPEN_AND_SAVE.values():
        saved = script.index(f"WriteLine('{_office_com._SAVED}')")
        assert script.index(".Close(") < saved < script.index("$app.Quit()")


def test_the_next_job_waits_for_the_last_program_to_exit(
    office: _FakeOffice, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exiting: list[str] = []

    class StillExiting:
        def wait(self, timeout: float) -> int:
            exiting.append("exited")
            return 0

    def saved_early(
        command: list[str], timeout: float, marker: str, env: dict[str, str] | None = None
    ) -> StillExiting:
        office(command, timeout, marker, env)
        exiting.append("saved")
        return StillExiting()

    monkeypatch.setattr(_office_com, "run_until_marker", saved_early)
    (tmp_path / "a.docx").write_bytes(b"x")

    for name in ("a.pdf", "b.pdf"):
        assert _office_com.convert(tmp_path / "a.docx", tmp_path / name, "pdf", 30)

    assert exiting[:3] == ["saved", "exited", "saved"]
