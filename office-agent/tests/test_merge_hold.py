"""The `hold` label keeps the required independent-review job of pr-text.yml red."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).parents[2] / ".github/workflows/pr-text.yml"


@pytest.mark.skipif(sys.platform == "win32", reason="the job runs in bash on Linux")
@pytest.mark.parametrize(
    ("labels", "gh_status", "passes"),
    [
        ("codex\nhold", 0, False),
        ("codex\nthreshold", 0, True),
        ("", 0, True),
        ("", 1, False),  # labels that can't be read must not count as "no hold"
    ],
)
def test_a_hold_fails_the_required_check(
    tmp_path: Path, labels: str, gh_status: int, passes: bool
) -> None:
    workflow = yaml.safe_load(WORKFLOW.read_bytes())
    assert {"labeled", "unlabeled"} <= set(workflow["on"]["pull_request"]["types"])
    steps = workflow["jobs"]["independent-review"]["steps"]
    step = next(s for s in steps if s.get("name") == "No hold on the pull request")
    gh = tmp_path / "gh"
    gh.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$LABELS\"\nexit {gh_status}\n", encoding="utf-8")
    gh.chmod(0o755)
    bash = shutil.which("bash")
    assert bash
    result = subprocess.run(
        [bash, "-e", "-c", step["run"]],
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "LABELS": labels,
            "PR_API": "repos/o/r/pulls/1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) is passes, result.stdout + result.stderr
