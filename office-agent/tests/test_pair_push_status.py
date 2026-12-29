from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.pair_push_status import WORKFLOW, check, check_current, status

FIRST, FINAL = "1" * 40, "2" * 40


def runs(sha, conclusion):
    if conclusion == "missing":
        return {"total_count": 0, "workflow_runs": []}
    return {
        "total_count": 1,
        "workflow_runs": [
            {
                "event": "push",
                "head_branch": "main",
                "path": WORKFLOW,
                "head_sha": sha,
                "run_attempt": 1,
                "status": "completed" if conclusion else "in_progress",
                "conclusion": conclusion,
            }
        ],
    }


@pytest.mark.parametrize(
    ("first", "final", "code"),
    [
        ("missing", "success", 2),
        (None, "success", 2),
        ("failure", "success", 1),
        ("cancelled", "success", 1),
        ("skipped", "success", 1),
        ("success", None, 2),
        (None, "failure", 1),
        ("success", "success", 0),
    ],
)
def test_both_own_push_receipts_required(first, final, code):
    answers = {FIRST: runs(FIRST, first), FINAL: runs(FINAL, final)}
    assert check(FIRST, FINAL, answers.__getitem__) == code


@pytest.mark.parametrize(
    ("field", "wrong"),
    [
        ("head_sha", FINAL),
        ("head_branch", "other"),
        ("path", "other.yml"),
        ("event", "pull_request"),
        ("run_attempt", 2),
        ("run_attempt", "1"),
        ("run_attempt", None),
    ],
)
def test_an_interleaved_or_wrong_run_is_not_evidence(field, wrong):
    data = runs(FIRST, "success")
    data["workflow_runs"][0][field] = wrong
    assert status(FIRST, data) == "unverified"


def test_duplicate_result_cannot_be_chosen_by_order():
    data = runs(FIRST, "success")
    data["workflow_runs"].append(runs(FIRST, "failure")["workflow_runs"][0])
    data["total_count"] = 2
    assert status(FIRST, data) == "unverified"


@pytest.mark.parametrize("pair", [(FIRST, FIRST), ("main", FINAL), (FIRST, "abc")])
def test_invalid_or_duplicate_sha_rejected_without_read(pair):
    with pytest.raises(ValueError):
        check(*pair, read=lambda _: pytest.fail("unexpected read"))


TREE = "3" * 40
SUBJECT = f"[ci] Second [ci-pair:{FIRST}:{TREE}] (#10)"


def actual(message=SUBJECT, parents=(FIRST,), tree=TREE, sha=FINAL):
    return {
        "sha": sha,
        "message": message,
        "tree": {"sha": tree},
        "parents": [{"sha": p} for p in parents],
    }


@pytest.mark.parametrize(
    ("before", "after", "code"),
    [
        ("success", "success", 0),
        (None, "success", 2),
        ("missing", "success", 2),
        ("failure", "success", 1),
        ("cancelled", "success", 1),
    ],
)
def test_restart_discovers_both_actual_shas(before, after, code):
    answers = {FIRST: runs(FIRST, before), FINAL: runs(FINAL, after)}
    events = []

    def read(sha):
        events.append(sha)
        return answers[sha]

    assert check_current(lambda: FINAL, lambda sha: actual(sha=sha), read) == code
    assert events == [FIRST, FINAL]


@pytest.mark.parametrize(
    "message",
    [
        "[ci] ordinary (#10)",
        "[ci] describe a pair without reserved prefix (#10)",
    ],
)
def test_unmarked_commit_requires_ordinary_gate(message):
    assert (
        check_current(
            lambda: FINAL, lambda _: actual(message), lambda _: pytest.fail("unexpected pair read")
        )
        == 3
    )


@pytest.mark.parametrize(
    "obj",
    [
        actual(SUBJECT + "\n" + SUBJECT),
        actual(SUBJECT.replace("[ci-pair:", "[CI-PAIR:")),
        actual(SUBJECT.replace(TREE, "abc")),
        actual("header\n" + SUBJECT),
        actual(SUBJECT + " extra"),
        actual(SUBJECT.replace("]", "", 2)),
        actual(parents=(FIRST, FINAL)),
        actual(parents=()),
        actual(parents=(TREE,)),
        actual(tree=FIRST),
        actual(sha=FIRST),
        actual(SUBJECT.replace(FIRST, FINAL), parents=(FINAL,)),
    ],
)
def test_invalid_pair_marker_never_releases_or_falls_back(obj):
    with pytest.raises(ValueError):
        check_current(lambda: FINAL, lambda _: obj, lambda _: pytest.fail("unexpected pair read"))


@pytest.mark.parametrize("message", [SUBJECT, "[ci] ordinary (#10)"])
def test_main_must_still_be_current_after_check(message):
    refs = iter((FINAL, TREE))
    with pytest.raises(ValueError, match="Main advanced"):
        check_current(
            lambda: next(refs), lambda _: actual(message), lambda sha: runs(sha, "success")
        )


def test_restart_does_not_treat_successful_retry_as_initial_evidence():
    def retried(sha):
        result = runs(sha, "success")
        if sha == FIRST:
            result["workflow_runs"][0]["run_attempt"] = 2
        return result

    assert check_current(lambda: FINAL, lambda _: actual(), retried) == 1


@pytest.mark.parametrize(("first_result", "code"), [("success", 0), ("failure", 1), (None, 2)])
def test_cli_reads_exact_current_main_and_both_workflows(monkeypatch, first_result, code, capsys):
    script = Path(__file__).parents[1] / "scripts/pair_push_status.py"
    root = "repos/OICWS/Coscribe"
    main = f"{root}/git/ref/heads/main"
    details = f"{root}/git/commits/{FINAL}"
    query = f"{root}/actions/workflows/office-agent-ci.yml/runs?event=push&branch=main"
    first = f"{query}&head_sha={FIRST}&per_page=2"
    final = f"{query}&head_sha={FINAL}&per_page=2"
    expected = [main, details, first, final] + ([main] if code == 0 else [])
    calls = []

    def fake_gh(argv, *, text):
        assert argv[:2] == ["gh", "api"] and text
        path = argv[2]
        calls.append(path)
        responses = {
            main: {"ref": "refs/heads/main", "object": {"type": "commit", "sha": FINAL}},
            details: actual(),
            first: runs(FIRST, first_result),
            final: runs(FINAL, "success"),
        }
        return json.dumps(responses[path])

    monkeypatch.setattr(subprocess, "check_output", fake_gh)
    monkeypatch.setattr(sys, "argv", [str(script)])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(script), run_name="__main__")
    assert stopped.value.code == code
    assert calls == expected
    assert (f"{FINAL} pair-verified" in capsys.readouterr().out) == (code == 0)
