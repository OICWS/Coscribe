"""Offline projections of trusted pre-merge evidence and fresh post-merge reads."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from scripts import merge_train as train

BASE, ROOT = "a" * 40, "b" * 40
OTHER = "c" * 40
REPO = "OICWS/Coscribe"
CALLER = ".github/workflows/merge-candidate.yml"
CALLEE = ".github/workflows/office-agent-ci.yml"
STAGES = (
    train.Prefix("31", "1" * 40, "4" * 40, False),
    train.Prefix("12", "2" * 40, "5" * 40, True),
    train.Prefix("28", "3" * 40, "6" * 40, True),
)
INPUTS = tuple((path, f"{i:040x}") for i, path in enumerate(sorted(train.INPUTS), 1))
RUN = train.Run(
    REPO,
    CALLER,
    93,
    BASE,
    REPO,
    CALLEE,
    BASE,
    BASE,
    "main",
    "workflow_dispatch",
    77,
    1,
    "completed",
    "success",
    ("31", "12", "28"),
    True,
    True,
)
Case = tuple[train.Plan, train.Evidence, train.Push]


def batch(count: int = 2) -> Case:
    """Three cumulative prefixes, in dispatch order, with a chosen number landed."""
    jobs = [train.Job("", "plan", 1, 77, 1, BASE, "completed", "success")]
    receipts, artifacts, history = [], [], []
    parent = BASE
    for i, p in enumerate(STAGES, 1):
        commit = f"{700 + i:040x}"
        history.append(train.Squash(p.number, p.head, commit, (parent,), p.tree))
        parent = commit
        # T1's canonical pre-checkout projection. The job itself is independently read.
        pinned = {
            "heads": " ".join(f"{s.number}:{s.head}" for s in STAGES[:i]),
            "trees": [ROOT, *(s.tree for s in STAGES[:i])],
            "inputs": dict(INPUTS),
            "through": p.number,
            "run": "77",
            "attempt": "1",
            "caller": f"{REPO}/{CALLER}@refs/heads/main",
            "workflow": CALLEE,
            "base": BASE,
        }
        raw = json.dumps(pinned, sort_keys=True, separators=(",", ":"))
        full = ["test", "desktop", "pdf-without-langgraph"]
        names = full + [
            "linux",
            "windows/plan",
            "windows/1",
            "windows/2",
            "windows/pytest",
            "report",
            "e2e",
        ]
        if p.e2e:
            names.extend(["e2e/1", "e2e/2"])
        for lane in names:
            check = len(jobs) + 1
            result = "skipped" if lane == "e2e" and not p.e2e else "success"
            jobs.append(train.Job(p.number, lane, check, 77, 1, BASE, "completed", result))
            if lane in full:
                digest = f"sha256:{check:064x}"
                name = f"prefix-77-1-{p.number}-{lane}"
                receipts.append(train.Receipt(raw, lane, check, 100 + check, digest))
                artifacts.append(train.Artifact(name, 100 + check, 77, BASE, digest, False))
    before = tuple(s.commit for s in history[: count - 1])
    plan = train.Plan(BASE, ROOT, STAGES, INPUTS, 93, 77, before, tuple(receipts))
    fresh = train.Evidence(RUN, 77, tuple(reversed(jobs)), tuple(reversed(artifacts)), True)
    after = history[count - 1].commit
    remaining = tuple((s.number, s.head) for s in STAGES[count:])
    push = train.Push(
        REPO,
        "push",
        "refs/heads/main",
        before[-1] if before else BASE,
        after,
        after,
        tuple(history[:count]),
        remaining,
        ("code",) * count,
    )
    return plan, fresh, push


@pytest.mark.parametrize("count", [1, 2, 3])
def test_match_is_advisory_and_default_off(count: int) -> None:
    case = batch(count)
    assert train.decide_main_check(*case).outcome == "FULL_REQUIRED"
    assert train.decide_main_check(*case, enabled=True) == ("MATCH", "advisory only")
    assert train.decide_main_check(case[0], None, case[2], enabled=True).outcome == "FULL_REQUIRED"
    assert train.check_prefix(*case) == train.check_prefix(*batch(count))


def test_a_fresh_ledger_rejects_an_old_push_and_a_fresh_push_rejects_an_old_ledger() -> None:
    first, _, old = batch(1)
    second, evidence, current = batch(2)
    assert train.check_prefix(second, evidence, old).outcome == "STOP"
    assert train.check_prefix(first, evidence, current).outcome == "STOP"


def test_a_missing_or_malformed_ledger_is_not_an_empty_ledger() -> None:
    plan, evidence, push = batch(1)
    invalid: tuple[Any, ...] = (None, "", [], {})
    for value in invalid:
        bad = replace(plan, landed=value)
        assert train.check_prefix(bad, evidence, push).outcome == "FULL_REQUIRED"


def test_invalid_plans_fall_back_before_comparing_the_squash() -> None:
    plan, evidence, push = batch()
    first, second, last = STAGES
    for changed in (
        (first, second, replace(last, e2e=False)),
        (first, second, replace(last, tree=second.tree)),
        (first, first, last),
    ):
        bad = replace(plan, prefixes=changed)
        assert train.check_prefix(bad, evidence, push).outcome == "FULL_REQUIRED"
    malformed: Any = {"success": True}
    assert train.check_prefix(plan, malformed, push).outcome == "FULL_REQUIRED"


@pytest.mark.parametrize(
    "i,change",
    [
        (0, {"head": OTHER}),
        (0, {"parents": (OTHER,)}),
        (0, {"tree": OTHER}),
        (0, {"commit": OTHER}),
        (1, {"number": "28"}),
        (1, {"parents": ()}),
        (1, {"parents": (OTHER,)}),
        (1, {"tree": OTHER}),
        (1, {"commit": OTHER}),
    ],
)
def test_each_actual_squash_is_bound_to_its_reviewed_head_and_parent(
    i: int, change: dict[str, Any]
) -> None:
    plan, evidence, push = batch()
    chain = list(push.history)
    chain[i] = replace(chain[i], **change)
    assert train.check_prefix(plan, evidence, replace(push, history=tuple(chain))).outcome == "STOP"


def test_unchanged_final_tree_does_not_justify_an_intervening_merge() -> None:
    plan, evidence, push = batch()
    first, second = push.history
    for change in (
        replace(push, history=(second, first)),
        replace(push, history=(first, replace(second, parents=(first.commit, OTHER)))),
        replace(push, before=OTHER, history=(first, replace(second, parents=(OTHER,)))),
        replace(push, live_main=OTHER),
        replace(push, remaining_heads=(("28", OTHER),)),
    ):
        assert train.check_prefix(plan, evidence, change).outcome == "STOP"


def test_ordinary_fallback_for_non_push_unclassified_and_reverted_control_changes() -> None:
    plan, evidence, push = batch()
    for change in (
        replace(push, event="schedule"),
        replace(push, event="pull_request"),
        replace(push, repository="fork/Coscribe"),
        replace(push, ref="refs/heads/other"),
        replace(push, before=""),
        replace(push, scopes=()),
        replace(push, scopes=("code",)),
        replace(push, scopes=("ci-policy", "code")),
        replace(push, scopes=("code", "docs")),
    ):
        assert train.check_prefix(plan, evidence, change).outcome == "FULL_REQUIRED"


@pytest.mark.parametrize(
    "field,wrong",
    [
        ("repository", "fork/Coscribe"),
        ("path", CALLEE),
        ("workflow_id", 88),
        ("head_sha", OTHER),
        ("workflow_sha", OTHER),
        ("callee_repository", "fork/Coscribe"),
        ("callee_path", CALLER),
        ("callee_sha", OTHER),
        ("run_id", 78),
        ("attempt", 2),
        ("attempt", True),
        ("event", "push"),
        ("pulls", ("12", "31", "28")),
        ("full_prefix", False),
        ("separately", "true"),
        ("branch", "pr"),
        ("status", "in_progress"),
        ("conclusion", "failure"),
    ],
)
def test_run_is_bound_to_the_trusted_workflow_and_dispatch(field: str, wrong: Any) -> None:
    plan, evidence, push = batch()
    changed = replace(evidence, run=replace(RUN, **{field: wrong}))
    assert train.check_prefix(plan, changed, push).outcome == "FULL_REQUIRED"


def test_missing_or_unsuccessful_job_anywhere_invalidates_the_projection() -> None:
    plan, evidence, push = batch()
    jobs = evidence.jobs
    for i, job in enumerate(jobs):
        wrong = "success" if job.conclusion == "skipped" else "skipped"
        for middle in ((), (job, job), (replace(job, conclusion=wrong),)):
            changed = replace(evidence, jobs=jobs[:i] + middle + jobs[i + 1 :])
            assert train.check_prefix(plan, changed, push).outcome == "FULL_REQUIRED"


def test_complete_successful_aggregate_cannot_cover_for_stale_or_failed_shards() -> None:
    plan, evidence, push = batch()
    job, *others = evidence.jobs
    for bad in (
        replace(job, check_id=others[0].check_id),
        replace(job, through="31"),
        replace(job, attempt=2),
        replace(job, run_id=78),
        replace(job, head_sha=OTHER),
        replace(job, conclusion="failure"),
        replace(job, conclusion="cancelled"),
        replace(job, status="in_progress"),
        replace(job, lane="unknown"),
    ):
        changed = replace(evidence, jobs=(bad, *others))
        assert train.check_prefix(plan, changed, push).outcome == "FULL_REQUIRED"


def test_independent_artifact_read_is_complete_current_and_bound_to_the_verified_zip() -> None:
    plan, evidence, push = batch()
    a, *others = evidence.artifacts
    for bad in (
        replace(evidence, all_pages=False),
        replace(evidence, active_run_id=76),
        replace(evidence, artifacts=tuple(others)),
        replace(evidence, artifacts=(a, a, *others)),
    ):
        assert train.check_prefix(plan, bad, push).outcome == "FULL_REQUIRED"
    for bad_artifact in (
        replace(a, expired=True),
        replace(a, digest=others[0].digest),
        replace(a, digest="sha256:" + "f" * 64),
        replace(a, artifact_id=others[0].artifact_id),
        replace(a, artifact_id=999),
        replace(a, run_id=78),
        replace(a, name=others[0].name),
        replace(a, head_sha=OTHER),
    ):
        changed = replace(evidence, artifacts=(bad_artifact, *others))
        assert train.check_prefix(plan, changed, push).outcome == "FULL_REQUIRED"


def test_even_a_green_run_cannot_replace_verified_checkout_records() -> None:
    plan, evidence, push = batch()
    r, *others = plan.verified
    for stale in (
        replace(plan, verified=()),
        replace(plan, verified=tuple(others)),
        replace(plan, verified=(r, r, *others)),
        replace(plan, inputs=INPUTS[:-1]),
        replace(plan, base_tree=OTHER),
        replace(plan, run_id=78),
        replace(plan, inputs=(*INPUTS[1:], ("unknown", OTHER))),
    ):
        assert train.check_prefix(stale, evidence, push).outcome == "FULL_REQUIRED"
    for bad in (
        replace(r, check_id=others[0].check_id),
        replace(r, lane="desktop"),
        replace(r, artifact_id=others[0].artifact_id),
        replace(r, plan='{"success":true}'),
        replace(r, plan=r.plan.replace('"attempt":"1"', '"attempt":"2","attempt":"1"')),
        replace(r, plan=r.plan.replace(STAGES[0].head, OTHER)),
        replace(r, plan=others[-1].plan),
    ):
        changed = replace(plan, verified=(bad, *others))
        assert train.check_prefix(changed, evidence, push).outcome == "FULL_REQUIRED"
