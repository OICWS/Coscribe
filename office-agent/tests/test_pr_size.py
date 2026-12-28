"""scripts/pr_size.py: a large pull request gets a warning and is never stopped."""

from __future__ import annotations

import subprocess

import pytest

from scripts import pr_size

SMALL = "10\t5\toffice-agent/src/coscribe/a.py\n-\t-\tdocs/log/screenshots/a.png\n"


def test_generated_files_and_the_log_do_not_count() -> None:
    rest = "9000\t0\toffice-agent/uv.lock\n800\t1\tsrc/locales/en/chat.json\n90\t0\tdocs/log/a.md\n"
    assert pr_size.changed_lines(SMALL + rest) == 15


@pytest.mark.parametrize(
    ("extra", "warns"), [("", False), ("585\t0\tb.py\n", False), ("586\t0\tb.py\n", True)]
)
def test_only_a_large_change_warns_and_none_fails(
    extra: str, warns: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(subprocess, "check_output", lambda *_, **__: SMALL + extra)
    assert pr_size.main(["--base", "a", "--head", "b"]) == 0
    assert ("::warning::" in capsys.readouterr().out) is warns
