"""The advisory job tests each prefix of the requested squash merges on the recorded base."""

import json
import subprocess
from pathlib import Path

import pytest

from scripts import merge_candidate as job


def test_plan_pins_ordered_heads(monkeypatch: pytest.MonkeyPatch) -> None:
    def get_pr(args: list[str]) -> bytes:
        sha = f"{int(args[-1].split('/')[-1]):040x}"
        return json.dumps({"state": "open", "base": {"ref": "main"}, "head": {"sha": sha}}).encode()

    monkeypatch.setattr(subprocess, "check_output", get_pr)
    batch = job.plan("3 1 4")
    assert [entry["through"] for entry in batch] == ["3", "1", "4"]
    for i, stage in enumerate(batch, 1):
        assert stage["heads"].split() == [f"{n}:{n:040x}" for n in [3, 1, 4][:i]]
    for bad in ("", "1 1", "1 --help"):
        with pytest.raises(ValueError):
            job.plan(bad)


def test_second_candidate_includes_first_change_and_records_parent_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    job.git("init", "--quiet")
    job.git("config", "user.name", "Test")
    job.git("config", "user.email", "test@example.invalid")
    job.git("remote", "add", "origin", str(tmp_path))
    job.git("commit", "--allow-empty", "-m", "base")
    base = job.git("rev-parse", "HEAD")

    def change(n: int, path: str) -> str:
        job.git("switch", "--detach", base)
        Path(path).write_text("yes", encoding="utf-8")
        job.git("add", path)
        job.git("commit", "-m", path)
        tip = job.git("rev-parse", "HEAD")
        job.git("update-ref", f"refs/pull/{n}/head", tip)
        return tip

    feature = change(1, "upload")
    dependency = change(2, "binary")
    output, summary = tmp_path / "output", tmp_path / "summary"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    job.prepare(base, f"1:{feature} 2:{dependency}")
    tip = output.read_text(encoding="utf-8").strip().removeprefix("commit=")
    assert job.git("ls-tree", "--name-only", tip).splitlines() == ["binary", "upload"]
    evidence = summary.read_text(encoding="utf-8")
    assert base in evidence and feature in evidence and dependency in evidence
    assert job.git("rev-parse", f"{feature}^{{tree}}") in evidence
    assert job.git("rev-parse", f"{tip}^{{tree}}") in evidence
    assert job.git("rev-parse", "HEAD") == dependency
    with pytest.raises(ValueError, match="changed"):
        job.prepare(base, f"1:{dependency}")


def test_only_the_trusted_steps_get_a_read_only_token() -> None:
    text = (Path(__file__).parents[2] / ".github/workflows/merge-candidate.yml").read_text(
        encoding="utf-8"
    )
    assert "workflow_dispatch:" in text and "pull_request_target" not in text
    assert "contents: read" in text and "pull-requests: read" in text and ": write" not in text
    assert text.count("persist-credentials: false") == 2
    checks = text.split("git switch --detach", 1)[1]
    assert "GH_TOKEN" not in checks and "github.token" not in checks
    assert "scripts/ci_scope.py --tests" in checks and "bash scripts/check.sh" in checks
