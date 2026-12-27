"""A pull request over its agent's limit, or pushed into a full queue, gives its runner back."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from scripts import ci_gate as gate

OWNERS = ["codex", "dots", "duet", "planner"]
OLD, NEW = "2026-12-22T08:00:00Z", "2026-12-24T08:00:00Z"


def _pull(number: int, *labels: str, created: str = NEW, **fields: Any) -> dict[str, Any]:
    return {
        "number": number,
        "created_at": created,
        "labels": [{"name": name} for name in labels],
        "user": {"type": "User"},
        "body": None,
        **fields,
    }


def test_the_sixth_open_pull_request_waits_and_the_first_five_do_not() -> None:
    pulls = [_pull(n, "bug", "duet") for n in range(1, 7)] + [_pull(7, "codex")]
    assert gate.ahead(6, pulls, OWNERS) == ("duet", [1, 2, 3, 4, 5])
    assert not any(gate.ahead(n, pulls, OWNERS)[1] for n in (1, 5, 7))
    assert gate.ahead(6, pulls[1:], OWNERS)[1] == []


@pytest.mark.parametrize(("name", "limit"), [("codex", 8), ("dots", 16), ("planner", 8)])
def test_an_agent_with_its_own_limit_may_have_that_many_open(name: str, limit: int) -> None:
    pulls = [_pull(n, name) for n in range(1, limit + 2)]
    assert gate.ahead(limit, pulls, OWNERS)[1] == []
    assert gate.ahead(limit + 1, pulls, OWNERS) == (name, list(range(1, limit + 1)))


def test_pull_requests_without_an_agents_label_share_one_limit() -> None:
    pulls = [_pull(n) for n in range(1, 7)]
    assert gate.ahead(6, pulls, OWNERS) == ("no agent's label", [1, 2, 3, 4, 5])


def test_older_pull_requests_finish_and_only_dots_waits_for_its_own() -> None:
    old = [_pull(n, "codex", created=OLD) for n in range(1, 9)]
    old += [_pull(n, "dots", created=OLD) for n in range(101, 117)]
    assert gate.ahead(8, old, OWNERS)[1] == []
    assert gate.ahead(18, old, OWNERS)[1] == []
    assert gate.ahead(20, [*old, _pull(20, "codex")], OWNERS)[1] == []
    assert len(gate.ahead(120, [*old, _pull(120, "dots")], OWNERS)[1]) == 16


def test_people_and_bots_have_no_limit() -> None:
    human = "## Area\r\n\r\nContributor: human\r\n"
    pulls = [_pull(n, body=human) for n in range(1, 8)]
    pulls += [_pull(n, user={"type": "Bot"}) for n in range(11, 18)]
    assert gate.ahead(7, pulls, OWNERS)[1] == []
    assert gate.ahead(17, pulls, OWNERS)[1] == []


@pytest.mark.parametrize(("queued", "pending", "code"), [(60, 40, 0), (60, 41, 1)])
def test_a_full_queue_stops_a_push(
    queued: int, pending: int, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    counts = {"queued": queued, "pending": pending}

    def api(path: str) -> dict[str, int]:
        return {"total_count": counts[path.split("status=")[1].split("&")[0]]}

    monkeypatch.setattr(gate, "_api", api)
    assert gate.main(["queue"]) == code


def test_the_job_fails_for_the_limit_when_the_queue_is_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pulls = [_pull(n, "duet") for n in range(1, 7)]
    monkeypatch.setattr(
        gate, "_api", lambda path: pulls if path.startswith("pulls?") else {"total_count": 0}
    )
    assert gate.main(["pr", "6"]) == 1
    assert "#1, #2, #3, #4, #5" in capsys.readouterr().out
    assert gate.main(["pr", "5"]) == 0


def test_a_second_attempt_passes_the_brake_so_merging_goes_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        gate, "_api", lambda path: [] if path.startswith("pulls?") else {"total_count": 700}
    )
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    assert gate.main(["pr", "6"]) == 1
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert gate.main(["pr", "6"]) == 0
    assert gate.main(["queue"]) == 1


@pytest.mark.parametrize(("waiting", "started"), [(0, [101, 102]), (99, [101]), (100, [])])
def test_turned_away_runs_start_again_while_there_is_room(
    waiting: int, started: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    pulls = [_pull(n, "duet", head={"sha": f"s{n}"}) for n in range(1, 8)]
    pulls.append(_pull(8, "planner", head={"sha": "s8"}))
    # 3 failed a real test, 4 passed, 5 has no run. 6 and 7 are still over the limit, and 8 was
    # already started again once and turned away by the older limits of its own commit.
    runs = {
        f"s{n}": [{"id": 100 + n, "conclusion": "failure", "run_attempt": 2 if n == 8 else 1}]
        for n in (1, 2, 3, 6, 7, 8)
    }
    runs["s4"] = [{"id": 104, "conclusion": "success"}]

    def api(path: str) -> Any:
        if path.startswith("pulls?"):
            return pulls
        if "/jobs" in path:
            step = "Checks" if "/103/" in path else gate.STEP
            return {"jobs": [{"steps": [{"name": step, "conclusion": "failure"}]}]}
        if "workflows/" in path:
            return {"workflow_runs": runs.get(path.split("head_sha=")[1], [])}
        return {"total_count": waiting if "status=queued" in path else 0}

    posted: list[int] = []
    monkeypatch.setattr(gate, "_api", api)
    monkeypatch.setattr(
        gate.subprocess, "run", lambda args, check: posted.append(int(args[-1].split("/")[-2]))
    )
    assert gate.main(["rerun"]) == 0
    assert posted == started


def test_the_step_the_rerun_looks_for_is_the_one_in_the_workflow() -> None:
    root = Path(__file__).parents[2]
    text = (root / ".github/workflows/office-agent-ci.yml").read_text(encoding="utf-8")
    assert f"- name: {gate.STEP}\n" in text
