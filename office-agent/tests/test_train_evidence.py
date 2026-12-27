"""Offline Actions-shaped records. These fixtures do not authenticate GitHub."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from scripts import merge_train as t
from scripts import train_evidence as adapter

BASE, ROOT, HEAD = "a" * 40, "b" * 40, "c" * 40
API = "https://api.github.com/repos/OICWS/Coscribe"
RUN, REPO, WORKFLOW = 77, 1365164982, 454600109
STAGES = (
    t.Prefix("2036", "1" * 40, "4" * 40, False),
    t.Prefix("2035", "2" * 40, "5" * 40, False),
    t.Prefix("2021", "3" * 40, "6" * 40, True),
)
PREPARE = [
    "Require the main candidate caller",
    "Verify cumulative trees on trusted main",
    "Check out the verified prefix",
    "Save the prefix checkout identity",
]
FULL = {
    "test": [
        "Decide what to check",
        "Install frontend dependencies",
        "Install coscribe",
        "Build Microsoft's schema check",
        "Checks",
    ],
    "desktop": ["Run npm ci", "Run npm run typecheck", "Run npm run test:browser"],
    "pdf-without-langgraph": ["Run the fixed PDF job without a graph executor"],
}
Case = tuple[adapter.Dispatch, adapter.Ledger, adapter.Read, t.Push]
Row = dict[str, Any]


def _zip(raw: bytes, *, extra: bool = False) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(zipfile.ZipInfo("prefix.json"), raw, zipfile.ZIP_DEFLATED)
        if extra:
            archive.writestr(zipfile.ZipInfo("other"), b"")
    return out.getvalue()


def _job(name: str, number: int, *steps: str) -> Row:
    return dict(
        name=name,
        id=number + 100,
        run_id=RUN,
        run_attempt=1,
        head_sha=BASE,
        check_run_url=f"{API}/check-runs/{number}",
        status="completed",
        conclusion="success" if steps else "skipped",
        steps=[dict(name=s, status="completed", conclusion="success") for s in steps] or None,
    )


def _pages(key: str, rows: list[Row]) -> tuple[adapter.Page, ...]:
    path = "attempts/1/jobs" if key == "jobs" else "artifacts"
    return tuple(
        adapter.Page(
            f"{API}/actions/runs/77/{path}?per_page=30&page={i // 30 + 1}",
            {"total_count": len(rows), key: rows[i : i + 30]},
        )
        for i in range(0, len(rows), 30)
    )


def _fixture(count: int = 2) -> Case:
    repo = dict(id=REPO, full_name="OICWS/Coscribe")
    callee = dict(path=f"OICWS/Coscribe/{t.CALLEE}@{BASE}", ref=t.MAIN, sha=BASE)
    run = dict(
        repository=repo,
        head_repository=repo.copy(),
        id=RUN,
        run_attempt=1,
        workflow_id=WORKFLOW,
        path=t.CALLER,
        head_sha=BASE,
        head_branch="main",
        event="workflow_dispatch",
        status="completed",
        conclusion="success",
        referenced_workflows=[callee],
    )
    inputs = tuple((p, f"{i:040x}") for i, p in enumerate(sorted(t.INPUTS), 1))
    jobs = [_job("plan", 1, "Run the trusted planner")]
    artifacts: list[Row] = []
    pinned, history = [], []
    archives = {}
    parent = BASE
    link = dict(
        repository_id=REPO, head_repository_id=REPO, id=RUN, head_sha=BASE, head_branch="main"
    )
    for i, p in enumerate(STAGES, 1):
        prefix = f"Through PR {p.number} / "
        steps = {
            "linux": ["Select tests for the entire prefix", "Test the merged tree"],
            "windows / plan": ["Decide what to check"],
            "windows / shard (1)": ["Tests"],
            "windows / shard (2)": ["Tests"],
            "windows / pytest": ["Require every Windows shard"],
            "report": ["Put the result on the head commits"],
        }
        if p.e2e:
            steps["e2e / Playwright shard 1/2"] = ["Specs"]
            steps["e2e / Playwright shard 2/2"] = ["Specs"]
            steps["e2e / playwright"] = ['Run test "success" = success']
        else:
            steps["e2e"] = []
        for label, names in steps.items():
            jobs.append(_job(prefix + label, len(jobs) + 1, *names))
        plan = dict(
            base=BASE,
            trees=[ROOT, *(s.tree for s in STAGES[:i])],
            inputs=dict(inputs),
            run="77",
            attempt="1",
            through=p.number,
            heads=" ".join(f"{s.number}:{s.head}" for s in STAGES[:i]),
            caller=f"OICWS/Coscribe/{t.CALLER}@refs/heads/main",
            workflow=t.CALLEE,
        )
        for lane, names in FULL.items():
            check, key = len(jobs) + 1, len(artifacts) + 700
            jobs.append(_job(prefix + "full-linux / " + lane, check, *PREPARE, *names))
            raw = dict(plan=plan, lane=lane, check=check)
            blob = _zip(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode())
            archives[key] = blob
            digest = "sha256:" + hashlib.sha256(blob).hexdigest()
            pinned.append(
                t.Receipt(
                    json.dumps(plan, sort_keys=True, separators=(",", ":")),
                    lane,
                    check,
                    key,
                    digest,
                )
            )
            artifacts.append(
                dict(
                    id=key,
                    name=f"prefix-77-1-{p.number}-{lane}",
                    workflow_run=link.copy(),
                    expired=False,
                    created_at="2026-12-26T13:27:57Z",
                    expires_at="2027-03-26T13:22:51Z",
                    size_in_bytes=len(blob),
                    digest=digest,
                )
            )
        history.append(t.Squash(p.number, p.head, f"{900 + i:040x}", (parent,), p.tree))
        parent = history[-1].commit
    artifacts.append(dict(id=900, name="windows-junit-pr2035-1", workflow_run=link.copy()))
    batch = t.Plan(BASE, ROOT, STAGES, inputs, WORKFLOW, RUN, (), tuple(pinned))
    request = adapter.Dispatch(
        batch,
        BASE,
        tuple(p.number for p in STAGES),
        ("code",) * 3,
        "full-linux",
        True,
        True,
        "Run the trusted planner",
        tuple(sorted((j["name"], j["id"], j["check_run_url"]) for j in jobs)),
    )
    ledger = adapter.Ledger(
        adapter.fingerprint(request), RUN, tuple(s.commit for s in history[: count - 1])
    )
    read = adapter.Read(
        run,
        deepcopy(run),
        _pages("jobs", jobs),
        _pages("artifacts", artifacts),
        archives,
        datetime(2026, 12, 26, 14, tzinfo=UTC),
    )
    tip = history[count - 1]
    push = t.Push(
        t.REPO,
        "push",
        t.MAIN,
        tip.parents[0],
        tip.commit,
        tip.commit,
        tuple(history[:count]),
        tuple((p.number, p.head) for p in STAGES[count:]),
        ("code",) * count,
    )
    return request, ledger, read, push


@pytest.mark.parametrize("i", [1, 2, 3])
def test_all_prefixes_are_advisory_only(i: int) -> None:
    case = _fixture(i)
    assert [len(p.body["jobs"]) for p in case[2].jobs] == [30, 3]
    assert adapter.diagnose(*case).outcome == "FULL_REQUIRED"
    assert adapter.diagnose(*case, enabled=True).outcome == "MATCH"


def test_a_retained_digest_is_independent_of_the_candidate_and_current_ledger() -> None:
    request, ledger, read, push = _fixture()
    assert ledger.dispatch_digest == adapter.fingerprint(_fixture(1)[0])
    for changed in (replace(ledger, active_run_id=78), replace(ledger, dispatch_digest="")):
        assert (
            adapter.diagnose(request, changed, read, push, enabled=True).outcome == "FULL_REQUIRED"
        )
    for changed_request in (
        replace(request, separately=False),
        replace(request, full_prefix=False),
        replace(request, pulls=tuple(reversed(request.pulls))),
        replace(request, workflow_sha=HEAD),
        replace(request, scopes=("ci", "code", "code")),
    ):
        seal = replace(ledger, dispatch_digest=adapter.fingerprint(changed_request))
        assert (
            adapter.diagnose(changed_request, seal, read, push, enabled=True).outcome
            == "FULL_REQUIRED"
        )
    for bad in (
        replace(push, before=HEAD),
        replace(push, live_main=HEAD),
        replace(push, remaining_heads=()),
        replace(push, history=tuple(reversed(push.history))),
    ):
        assert adapter.diagnose(request, ledger, read, bad, enabled=True).outcome == "STOP"
    assert (
        adapter.diagnose(request, ledger, read, replace(push, scopes=()), enabled=True).outcome
        == "FULL_REQUIRED"
    )


def test_pagination_never_merges_different_or_incomplete_page_sets() -> None:
    request, ledger, read, push = _fixture()
    first, last = read.jobs
    for pages in (
        (),
        (first,),
        (first, first),
        (last, first),
        (first, replace(last, url=last.url.replace("attempts/1", "attempts/2"))),
        (first, replace(last, body={**last.body, "total_count": 34})),
    ):
        result = adapter.diagnose(request, ledger, replace(read, jobs=pages), push, enabled=True)
        assert result.outcome == "FULL_REQUIRED"
    for rows in (read.jobs[0].body["jobs"], read.artifacts[0].body["artifacts"]):
        rows[1]["id"] = rows[0]["id"]
        assert (
            adapter.diagnose(request, ledger, read, push, enabled=True).outcome == "FULL_REQUIRED"
        )
        rows[1]["id"] += 1


def test_records_can_reorder_but_receipts_cannot_disappear_on_a_later_page() -> None:
    request, ledger, read, push = _fixture()
    jobs = [row for page in read.jobs for row in page.body["jobs"]]
    artifacts = read.artifacts[0].body["artifacts"]
    reports = [dict(artifacts[-1], id=i, name=f"report-{i}") for i in range(1, 22)]
    changed = replace(
        read,
        jobs=_pages("jobs", jobs[::-1]),
        artifacts=_pages("artifacts", reports + artifacts[::-1]),
    )
    assert adapter.diagnose(request, ledger, changed, push, enabled=True).outcome == "MATCH"
    truncated = replace(changed, artifacts=changed.artifacts[:1])
    assert (
        adapter.diagnose(request, ledger, truncated, push, enabled=True).outcome == "FULL_REQUIRED"
    )


@pytest.mark.parametrize(
    "key,value",
    [
        ("repository", {"id": 1, "full_name": t.REPO}),
        ("head_repository", {"id": REPO, "full_name": "fork"}),
        ("workflow_id", True),
        ("id", 78),
        ("path", t.CALLEE),
        ("head_sha", HEAD),
        ("run_attempt", 2),
        ("event", "push"),
        ("status", "queued"),
        ("conclusion", "failure"),
        ("referenced_workflows", []),
    ],
)
def test_both_run_reads_must_match(key: str, value: Any) -> None:
    request, ledger, read, push = _fixture()
    for row in (read.attempt, read.latest):
        saved = row[key]
        row[key] = value
        assert (
            adapter.diagnose(request, ledger, read, push, enabled=True).outcome == "FULL_REQUIRED"
        )
        row[key] = saved


@pytest.mark.parametrize("view", ["attempt", "latest"])
@pytest.mark.parametrize(
    "fault", ["branch-path", "other-sha", "other-ref", "other-path", "fork", "duplicate", "no-ref"]
)
def test_callee_requires_pinned_path_sha_and_independent_main_ref(view: str, fault: str) -> None:
    request, ledger, read, push = _fixture()
    callees = getattr(read, view)["referenced_workflows"]
    callee = callees[0]
    if fault == "branch-path":
        callee["path"] = f"{t.REPO}/{t.CALLEE}@{t.MAIN}"
    elif fault == "other-sha":
        callee["sha"] = HEAD
    elif fault == "other-ref":
        callee["ref"] = "refs/heads/other"
    elif fault == "other-path":
        callee["path"] = f"{t.REPO}/{t.CALLEE}@{HEAD}"
    elif fault == "fork":
        callee["path"] = f"fork/Coscribe/{t.CALLEE}@{BASE}"
    elif fault == "duplicate":
        callees.append(callee.copy())
    else:
        del callee["ref"]
    assert (
        adapter.diagnose(request, ledger, read, push, enabled=True).outcome == "FULL_REQUIRED"
    )


def test_every_lane_requires_the_original_check_and_steps() -> None:
    request, ledger, read, push = _fixture()
    rows = [row for page in read.jobs for row in page.body["jobs"]]
    for row in rows:
        saved = row.copy()
        for k, v in (
            ("id", 999),
            ("conclusion", "failure"),
            ("steps", ["unknown"]),
            ("name", "other"),
            ("check_run_url", "https://other/check-runs/1"),
            ("check_run_url", f"{API}/check-runs/999"),
            ("run_attempt", 2),
        ):
            row[k] = v
            assert (
                adapter.diagnose(request, ledger, read, push, enabled=True).outcome
                == "FULL_REQUIRED"
            )
            row.update(saved)
        missing = _pages("jobs", [j for j in rows if j is not row])
        result = adapter.diagnose(request, ledger, replace(read, jobs=missing), push, enabled=True)
        assert result.outcome == "FULL_REQUIRED"
    rows[1]["steps"][-1]["conclusion"] = "skipped"
    assert adapter.diagnose(request, ledger, read, push, enabled=True).outcome == "FULL_REQUIRED"


@pytest.mark.parametrize(
    "field,bad",
    [
        ("name", "prefix-77-2-2036-test"),
        ("expired", True),
        ("expires_at", "2026-12-26T14:00:00Z"),
        ("created_at", "2026-12-26T14:01:00Z"),
        ("id", 1000),
        ("size_in_bytes", 1),
        ("digest", "sha256:" + "f" * 64),
        ("workflow_run", {}),
    ],
)
def test_artifact_identity(field: str, bad: Any) -> None:
    case = _fixture()
    case[2].artifacts[0].body["artifacts"][0][field] = bad
    assert adapter.diagnose(*case, enabled=True).outcome == "FULL_REQUIRED"


def test_even_rehashed_archives_must_contain_one_exact_receipt() -> None:
    request, ledger, read, push = _fixture()
    first, *others = request.batch.verified
    row = read.artifacts[0].body["artifacts"][0]
    for blob in (
        b"not a zip",
        _zip(b'{"success":true}'),
        _zip(b"", extra=True),
        read.archives[701],
    ):
        digest = "sha256:" + hashlib.sha256(blob).hexdigest()
        row.update(digest=digest, size_in_bytes=len(blob))
        read.archives[700] = blob
        batch = replace(request.batch, verified=(replace(first, digest=digest), *others))
        bad = replace(request, batch=batch)
        seal = replace(ledger, dispatch_digest=adapter.fingerprint(bad))
        assert adapter.diagnose(bad, seal, read, push, enabled=True).outcome == "FULL_REQUIRED"
