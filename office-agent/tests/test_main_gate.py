"""The merger's gate: no unfinished or failed run on `main` is forgotten (decision 0110)."""

from __future__ import annotations

import copy
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts import main_gate as gate


def sha(n: int) -> str:
    return f"{n:040x}"


class GitHub:
    """`main` as commits 1..n. Statuses live here, so a new call is a restarted merger."""

    def __init__(self, commits: int = 1) -> None:
        self.commits = commits
        self.runs: dict[str, list[dict[str, Any]]] = {}
        self.statuses: dict[str, dict[str, dict[str, Any]]] = {}
        self.broken = ""
        for n in range(1, commits + 1):
            self.run(n)

    def run(
        self, n: int, status: str = "completed", conclusion: str | None = "success", **more: Any
    ) -> None:
        self.runs[sha(n)] = [
            {
                "event": "push",
                "head_branch": "main",
                "head_sha": sha(n),
                "path": gate.WORKFLOW,
                "html_url": f"https://run/{n}",
                "run_attempt": 1,
                "status": status,
                "conclusion": conclusion,
                **more,
            }
        ]

    def merge(self, status: str = "in_progress", conclusion: str | None = None) -> int:
        self.commits += 1
        self.run(self.commits, status, conclusion)
        return self.commits

    def __call__(self, path: str, fields: dict[str, str] | None) -> Any:
        if self.broken and self.broken in path:
            raise subprocess.CalledProcessError(1, "gh")
        if fields is not None:
            kept = {"description": "", "target_url": None, **fields}
            self.statuses.setdefault(path.rsplit("/", 1)[1], {})[fields["context"]] = kept
            return {}
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": sha(self.commits)}}
        if found := re.search(r"head_sha=(\w+)", path):
            runs = self.runs.get(found[1], [])
            return {"total_count": len(runs), "workflow_runs": runs}
        if found := re.search(r"/commits/(\w+)/status", path):
            return {"statuses": list(self.statuses.get(found[1], {}).values())}
        page = int(re.search(r"&page=(\d+)", path)[1])  # type: ignore[index]
        newest = self.commits - 100 * (page - 1)
        return [
            {"sha": sha(n), "parents": [{"sha": sha(n - 1)}] if n > 1 else []}
            for n in range(newest, max(newest - 100, 0), -1)
        ]

    def recorded(self, n: int) -> str:
        return str(self.statuses[sha(n)][gate.RUN]["state"])


def merger(github: GitHub) -> int:
    """The workflow records, then the merger looks, with access that only reads."""
    gate.main(["--record"], github)
    return reader(github)


def reader(github: GitHub) -> int:
    def read(path: str, fields: dict[str, str] | None) -> Any:
        assert fields is None, "the merger's access does not allow writing"
        return github(path, fields)

    return gate.main([], read)


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate.check, "__defaults__", (False, lambda _: None, 7))


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> GitHub:
    monkeypatch.setattr(gate, "START", sha(1))
    return GitHub()


def test_an_unfinished_run_is_recorded_and_does_not_hold_up_merging(github: GitHub) -> None:
    n = github.merge()
    assert merger(github) == gate.GO
    status = github.statuses[sha(n)][gate.RUN]
    assert (status["state"], status["target_url"]) == ("pending", f"https://run/{n}")


def test_a_late_failure_stops_merging_behind_more_than_a_hundred_commits(github: GitHub) -> None:
    slow = github.merge()
    for _ in range(150):
        github.merge("completed", "success")
    assert merger(github) == gate.GO
    github.run(slow, conclusion="failure")
    assert merger(github) == gate.RED


def test_a_recorded_failure_holds_while_it_runs_again_or_its_run_is_gone(github: GitHub) -> None:
    n = github.merge("completed", "failure")
    assert merger(github) == gate.RED
    github.run(n, "in_progress", None, run_attempt=2)
    assert merger(github) == gate.RED
    github.runs[sha(n)] = []
    assert merger(github) == gate.RED
    github.run(n, run_attempt=2)
    assert merger(github) == gate.GO


@pytest.mark.parametrize(
    "change",
    [
        {"conclusion": "cancelled"},
        {"conclusion": "skipped"},
        {"conclusion": None},
        {"status": "something-new", "conclusion": None},
        {"status": "in_progress", "conclusion": None, "run_attempt": 2},
        {"head_sha": sha(99)},
        {"event": "schedule"},
    ],
)
def test_an_uncertain_run_holds(github: GitHub, change: dict[str, Any]) -> None:
    github.run(github.merge(), **change)
    assert merger(github) == gate.HOLD


def test_a_missing_run_holds_and_one_that_appears_does_not(github: GitHub) -> None:
    n = github.merge()
    github.runs[sha(n)] = []
    assert merger(github) == gate.HOLD
    assert github.recorded(n) == "error"

    def appears(_: float) -> None:
        github.run(n, "queued", None)

    assert gate.check(github, wait=appears) == gate.GO


@pytest.mark.parametrize("path", ["git/ref", "/commits?", "/status?", "head_sha="])
def test_an_unreadable_answer_holds(github: GitHub, path: str) -> None:
    github.merge()
    github.broken = path
    assert merger(github) == gate.HOLD


def test_records_that_cannot_be_written_fail_the_workflow_and_hide_nothing(github: GitHub) -> None:
    n = github.merge()
    github.broken = "/statuses/"
    assert gate.main(["--record"], github) == gate.HOLD
    assert reader(github) == gate.GO
    github.run(n, conclusion="failure")
    assert reader(github) == gate.RED
    github.run(n, "in_progress", None, run_attempt=2)
    assert reader(github) == gate.HOLD


def test_recording_a_red_main_is_not_a_failed_recording(github: GitHub) -> None:
    n = github.merge("completed", "failure")
    assert gate.main(["--record"], github) == gate.GO
    assert github.recorded(n) == "failure"


def test_only_the_workflow_that_records_may_write_statuses() -> None:
    path = Path(__file__).parents[2] / ".github/workflows/main-gate.yml"
    workflow = yaml.safe_load(path.read_bytes())
    assert workflow["permissions"] == {"actions": "read", "contents": "read", "statuses": "write"}
    ci = yaml.safe_load((path.parent / Path(gate.WORKFLOW).name).read_bytes())
    assert workflow["on"]["workflow_run"]["workflows"] == [ci["name"]]
    assert workflow["jobs"]["record"]["if"] == "github.ref == 'refs/heads/main'"


def test_the_checkpoint_stops_before_the_oldest_unsettled_commit(github: GitHub) -> None:
    passed, running, newer = (github.merge("completed", "success"), github.merge(), github.merge())
    github.run(newer)
    merger(github)
    marked = [n for n in range(1, newer + 1) if gate.CHECKPOINT in github.statuses.get(sha(n), {})]
    assert marked == [passed]
    github.run(running)
    merger(github)
    assert gate.CHECKPOINT in github.statuses[sha(newer)]


def test_only_a_later_passed_run_settles_a_failure(github: GitHub) -> None:
    bad, fix = github.merge("completed", "failure"), github.merge()
    settle = ["--settle", sha(bad), "--by", sha(fix)]
    assert gate.main(settle, github) == gate.HOLD
    assert merger(github) == gate.RED
    github.run(fix)
    assert gate.main(["--settle", sha(fix), "--by", sha(bad)], github) == gate.HOLD
    assert merger(github) == gate.RED, "a later green run alone does not clear it"
    assert gate.main(settle, github) == gate.GO
    assert merger(github) == gate.GO


def test_without_a_checkpoint_everything_since_the_start_is_tracked(github: GitHub) -> None:
    bad = github.merge("completed", "failure")
    for _ in range(1100):
        github.merge("completed", "success")
    github.statuses.clear()
    assert merger(github) == gate.RED
    assert github.recorded(bad) == "failure"


def test_a_history_without_the_start_holds(github: GitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate, "START", sha(0))
    assert merger(github) == gate.HOLD


@pytest.mark.parametrize("path", ["/commits?", "/status?"])
def test_an_unreadable_history_is_not_a_fresh_start(github: GitHub, path: str) -> None:
    bad = github.merge("completed", "failure")
    github.merge("completed", "success")
    assert merger(github) == gate.RED
    before = copy.deepcopy(github.statuses)
    github.broken = path
    assert merger(github) == gate.HOLD
    assert github.statuses == before, "nothing is settled or moved on a guess"
    github.broken = ""
    assert merger(github) == gate.RED
    assert github.recorded(bad) == "failure"


def test_main_moving_during_the_check_holds(
    github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    tips = iter([sha(1), sha(2)])
    monkeypatch.setattr(gate, "tip", lambda _: next(tips))
    assert reader(github) == gate.HOLD
