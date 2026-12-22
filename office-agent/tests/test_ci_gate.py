"""A pull request over its agent's limit, or pushed into a full queue, gives its runner back."""

from __future__ import annotations

from typing import Any

import pytest

from scripts import ci_gate as gate

OWNERS = ["codex", "dots", "planner"]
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
    pulls = [_pull(n, "bug", "codex") for n in range(1, 7)] + [_pull(7, "planner")]
    assert gate.ahead(6, pulls, OWNERS) == ("codex", [1, 2, 3, 4, 5])
    assert not any(gate.ahead(n, pulls, OWNERS)[1] for n in (1, 5, 7))
    assert gate.ahead(6, pulls[1:], OWNERS)[1] == []


def test_pull_requests_without_an_agents_label_share_one_limit() -> None:
    pulls = [_pull(n) for n in range(1, 7)]
    assert gate.ahead(6, pulls, OWNERS) == ("no agent's label", [1, 2, 3, 4, 5])


def test_older_pull_requests_finish_and_only_dots_waits_for_its_own() -> None:
    old = [_pull(n, "codex", created=OLD) for n in range(1, 9)]
    old += [_pull(n, "dots", created=OLD) for n in range(11, 19)]
    assert gate.ahead(8, old, OWNERS)[1] == []
    assert gate.ahead(18, old, OWNERS)[1] == []
    assert gate.ahead(20, [*old, _pull(20, "codex")], OWNERS)[1] == []
    assert len(gate.ahead(20, [*old, _pull(20, "dots")], OWNERS)[1]) == 8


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
