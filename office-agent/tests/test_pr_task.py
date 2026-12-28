"""scripts/pr_task.py: a pull request names its task, and two never work on the same one."""

from __future__ import annotations

from typing import Any

import pytest

from scripts import pr_task


def _pull(number: int, issue: str = "Task: 49-1", **fields: Any) -> dict[str, Any]:
    return {
        "number": number,
        "created_at": "2027-01-10T00:00:00Z",
        "user": {"type": "User"},
        "body": f"## Issue\n\n{issue}\n\n## Area\n\ntools\n",
        **fields,
    }


@pytest.mark.parametrize(
    ("issue", "expected"),
    [
        ("Task: 49-3", {"49-3"}),
        ("Part of #9\r\nTask: 49-3, 49-4b.\r\n", {"49-3", "49-4B"}),
        ("- task: m4", {"M4"}),
        ("Fixes bug 404 in #2065", {"bug 404"}),
        ("Fixes bugs 404, 405 and 406 in #2065", {"bug 404", "bug 405", "bug 406"}),
        ("<!-- Task: 49-3 --> Closes #1", set()),
    ],
)
def test_the_ids_a_description_names(issue: str, expected: set[str]) -> None:
    assert pr_task.tasks(_pull(1, issue)["body"]) == (expected, [])


def test_a_pull_request_needs_an_id_or_a_reason() -> None:
    assert "names no task" in pr_task.problems(1, [_pull(1, "Closes #7")])[0]
    assert "not a task ID" in pr_task.problems(1, [_pull(1, "Task: soon")])[0]
    assert pr_task.problems(1, [_pull(1, "none: a typo")]) == []
    human = "Closes #7\n\nContributor: human"
    assert pr_task.problems(1, [_pull(1, human)]) == []
    assert pr_task.problems(1, [_pull(1, "bump", user={"type": "Bot"})]) == []


def test_the_older_of_two_pull_requests_keeps_the_task() -> None:
    pulls = [_pull(5, "Task: 49-2, 49-1"), _pull(3), _pull(4, "Task: 49-9")]
    assert pr_task.problems(3, pulls) == []
    assert pr_task.problems(5, pulls) == [
        "#3 is open for 49-1 already. Ask the coordinator who does it."
    ]


@pytest.mark.parametrize(
    ("start", "code"),
    [("", 0), ("2027-01-10T00:00:00Z", 1), ("2027-01-11T00:00:00Z", 0)],
)
def test_only_pull_requests_opened_after_the_start_fail(
    start: str, code: int, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(pr_task.ci_gate, "open_pulls", lambda: [_pull(1, "Closes #7")])
    monkeypatch.setattr(pr_task.ci_gate, "policy", lambda: {"tasks": {"required_from": start}})
    assert pr_task.main(["1"]) == code
    assert ("::error::" if code else "::notice::") in capsys.readouterr().out
