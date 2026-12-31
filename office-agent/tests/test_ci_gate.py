"""A pull request over the shared AI limit, or pushed into a full queue, gives its runner back."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from scripts import ci_gate as gate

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


def _mixed_pulls() -> list[dict[str, Any]]:
    return [
        _pull(1, "codex", created=OLD),
        _pull(2, "dots", draft=True),
        _pull(3, "duet"),
        _pull(4, "planner"),
        _pull(5),
        _pull(6, "bug", "enhancement"),
        _pull(7, "codex", "dots"),
        _pull(8, "documentation", draft=True),
        _pull(9),
    ]


@pytest.fixture
def default_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate, "_utc_now", lambda: datetime(2027, 1, 2, tzinfo=UTC))


@pytest.mark.usefixtures("default_window")
def test_the_ninth_ai_pull_waits_and_the_first_eight_do_not(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pulls = _mixed_pulls()
    monkeypatch.setattr(
        gate,
        "_api",
        lambda path: list(reversed(pulls)) if path.startswith("pulls?") else {"total_count": 0},
    )
    for number in range(1, 9):
        assert gate.main(["pr", str(number)]) == 0
    capsys.readouterr()
    assert gate.main(["pr", "9"]) == 1
    assert "#1, #2, #3, #4, #5, #6, #7, #8" in capsys.readouterr().out
    # Closing one of the first eight, including a draft, makes room.
    pulls.pop(1)
    assert gate.main(["pr", "9"]) == 0


@pytest.mark.usefixtures("default_window")
def test_people_and_bots_never_occupy_ai_room(monkeypatch: pytest.MonkeyPatch) -> None:
    human = "## Area\r\n\r\nContributor: human\r\n"
    pulls = [_pull(n, "codex", body=human) for n in range(1, 9)]
    pulls += [_pull(n, "dots", user={"type": "Bot"}) for n in range(9, 17)]
    pulls += [_pull(n, "duet", draft=True) for n in range(17, 26)]
    monkeypatch.setattr(
        gate, "_api", lambda path: pulls if path.startswith("pulls?") else {"total_count": 0}
    )
    for n in range(1, 25):
        assert gate.main(["pr", str(n)]) == 0
    assert gate.main(["pr", "25"]) == 1
    pulls.append(_pull(26, body=human))
    pulls.append(_pull(27, user={"type": "Bot"}))
    assert gate.main(["pr", "26"]) == gate.main(["pr", "27"]) == 0


@pytest.mark.usefixtures("default_window")
def test_open_pull_limit_reads_all_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    pulls = _mixed_pulls()[:8] + [_pull(n, body="Contributor: human") for n in range(9, 101)]
    pulls.append(_pull(101))
    pages: list[int] = []

    def api(path: str) -> Any:
        if path.startswith("pulls?"):
            page = int(path.rsplit("=", 1)[-1])
            pages.append(page)
            return pulls[(page - 1) * 100 : page * 100]
        return {"total_count": 0}

    monkeypatch.setattr(gate, "_api", api)
    assert gate.main(["pr", "101"]) == 1
    assert pages == [1, 2]
    pulls.pop(0)
    assert gate.main(["pr", "101"]) == 0


@pytest.mark.parametrize(("queued", "pending", "code"), [(60, 40, 0), (60, 41, 1)])
def test_a_full_queue_stops_a_push(
    queued: int, pending: int, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    counts = {"queued": queued, "pending": pending}

    def api(path: str) -> dict[str, int]:
        return {"total_count": counts[path.split("status=")[1].split("&")[0]]}

    monkeypatch.setattr(gate, "_api", api)
    assert gate.main(["queue"]) == code


@pytest.mark.usefixtures("default_window")
def test_the_job_fails_for_the_limit_when_the_queue_is_empty(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pulls = [_pull(n) for n in range(1, 10)]
    monkeypatch.setattr(
        gate, "_api", lambda path: pulls if path.startswith("pulls?") else {"total_count": 0}
    )
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert gate.main(["pr", "9"]) == 1
    assert "#1, #2, #3, #4, #5, #6, #7, #8" in capsys.readouterr().out
    assert gate.main(["pr", "8"]) == 0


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
@pytest.mark.usefixtures("default_window")
def test_turned_away_runs_start_again_while_there_is_room(
    waiting: int, started: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    pulls = [_pull(n, head={"sha": f"s{n}"}) for n in range(1, 11)]
    pulls[7]["labels"] = [{"name": "planner"}]
    # 3 failed a real test, 4 passed, 5 to 7 have no run. 9 and 10 are still over the shared limit,
    # and 8 was already started again once and turned away by the older limits of its own commit.
    runs = {
        f"s{n}": [{"id": 100 + n, "conclusion": "failure", "run_attempt": 2 if n == 8 else 1}]
        for n in (1, 2, 3, 8, 9, 10)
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

_START = datetime(2026, 12, 31, 7, tzinfo=UTC)
_END = datetime(2027, 1, 1, 7, tzinfo=UTC)
_TICK = timedelta(microseconds=1)


@pytest.mark.parametrize(
    ("instant", "limit"),
    [
        (_START - _TICK, 8),
        (_START, 12),
        (_END - _TICK, 12),
        (_END, 8),
        (_END + _TICK, 8),
        (_START.replace(tzinfo=None), 8),
        (_START.astimezone(timezone(timedelta(hours=-7))), 8),
        ("2026-12-31T12:00:00Z", 8),
        (None, 8),
    ],
)
def test_one_day_admission(monkeypatch: pytest.MonkeyPatch, instant: object, limit: int) -> None:
    pulls = [_pull(1, user={"type": "Bot"}), _pull(2, body="Contributor: human")]
    pulls += [_pull(n, draft=n % 2 == 0) for n in range(3, 16)]
    monkeypatch.setattr(gate, "_utc_now", lambda: instant)
    monkeypatch.setattr(gate, "open_pulls", lambda: list(reversed(pulls)))
    monkeypatch.setattr(gate, "waiting", lambda: 0)
    assert gate.policy()["max_open"] == 8
    assert gate._max_open() == limit
    for n in range(3, 16):
        assert gate.main(["pr", str(n)]) == int(n > 2 + limit)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert gate.main(["pr", str(3 + limit)]) == 1


def test_clock_failure_keeps_default(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable() -> datetime:
        raise OSError("clock unavailable")

    monkeypatch.setattr(gate, "_utc_now", unavailable)
    assert gate._max_open() == 8


def test_expiry_keeps_older_drafts_and_drains_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    now = _END - _TICK
    monkeypatch.setattr(gate, "_utc_now", lambda: now)
    pulls = [_pull(n, draft=n == 1, head={"sha": str(n)}) for n in range(1, 13)]
    monkeypatch.setattr(gate, "open_pulls", lambda: pulls.copy())
    monkeypatch.setattr(gate, "waiting", lambda: 0)
    assert gate.main(["pr", "12"]) == 0
    now = _END
    assert gate.main(["pr", "12"]) == 1
    assert gate.main(["pr", "1"]) == 0

    # Model ordinary merges of older ready PRs. The oldest draft stays open.
    started: list[int] = []

    def api(path: str) -> Any:
        if path.startswith("actions/workflows/"):
            n = int(path.split("head_sha=")[1])
            if n < 9 or n in started:
                return {"workflow_runs": []}
            return {"workflow_runs": [{"id": n, "conclusion": "failure", "run_attempt": 1}]}
        assert "/jobs?" in path
        return {"jobs": [{"steps": [{"name": gate.STEP, "conclusion": "failure"}]}]}

    def record(args: list[str], check: bool) -> None:
        assert check and args[-1].endswith("/rerun-failed-jobs")
        started.append(int(args[-1].split("/")[-2]))

    monkeypatch.setattr(gate, "_api", api)
    monkeypatch.setattr(gate.subprocess, "run", record)
    for freed in range(5):
        assert [p["number"] for p in pulls if not gate.ahead(p["number"], pulls)] == [
            1, *range(2 + freed, 9 + freed)
        ]
        assert gate.ahead(13, [*pulls, _pull(13)])
        assert gate.main(["rerun"]) == 0
        assert started == list(range(9, 9 + freed))
        assert pulls[0]["draft"] and len(pulls) == 12 - freed
        pulls.pop(1)
    assert not gate.ahead(13, [*pulls, _pull(13)])
