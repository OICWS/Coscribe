"""Offline adapter for an already authenticated train. No GitHub or Git access.

The dispatcher retains the exact request and verified T1 batch before the first
squash. The merger independently supplies its active ledger and fresh T2 Git facts.
Only an authenticated reader may supply the run, pages and original ZIPs. Neither
an artifact nor its digest can establish who ran a job or what was tested.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import zipfile
import zlib
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import Any

from scripts import merge_train as train

REPOSITORY_ID = 1365164982
WORKFLOW_ID = 454600109
API = f"https://api.github.com/repos/{train.REPO}"
Row = dict[str, Any]


@dataclass(frozen=True)
class Dispatch:
    batch: train.Plan  # Retained only after T1 verify_batch on unchanged main.
    workflow_sha: str  # Trusted caller context, not derived from the run's head.
    pulls: tuple[str, ...]
    scopes: tuple[str, ...]  # Independent per-diff classifications, including reversions.
    full_job: str  # Exact reusable job display label from the pinned caller.
    separately: bool
    full_prefix: bool
    planner_step: str
    # Sorted (display name, job ID, check URL) from the verified pre-merge attempt.
    bindings: tuple[tuple[str, int, str], ...]


@dataclass(frozen=True)
class Ledger:
    dispatch_digest: str
    active_run_id: int
    landed: tuple[str, ...]


@dataclass(frozen=True)
class Page:
    url: str
    body: Row


@dataclass(frozen=True)
class Read:
    attempt: Row
    latest: Row  # The current run as well as the historical attempt, to detect reruns.
    jobs: tuple[Page, ...]
    artifacts: tuple[Page, ...]
    archives: dict[int, bytes]  # Only the checkout receipts, keyed by artifact ID.
    observed_at: datetime  # Trusted reader time, independent of artifact metadata.


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def fingerprint(dispatch: Dispatch) -> str:
    """Retain in the trusted ledger, never alongside a candidate-supplied self-report."""
    return hashlib.sha256(_canonical(asdict(dispatch))).hexdigest()


def _require(ok: object) -> None:
    if not ok:
        raise ValueError("incomplete or inconsistent train evidence")


def _id(value: int) -> int:
    _require(type(value) is int and value > 0)
    return value


def _pages(run: int, pages: tuple[Page, ...], collection: str) -> list[Row]:
    # The jobs endpoint defaults to the latest attempt. Always request the pinned one.
    path = "attempts/1/jobs" if collection == "jobs" else "artifacts"
    total = _id(pages[0].body["total_count"])
    _require(type(pages) is tuple and len(pages) == (total + 29) // 30)
    rows: list[Row] = []
    for number, page in enumerate(pages, 1):
        items = page.body[collection]
        _require(
            page.url == f"{API}/actions/runs/{run}/{path}?per_page=30&page={number}"
            and _id(page.body["total_count"]) == total
            and type(items) is list
            and len(items) == min(30, total - len(rows))
        )
        rows.extend(items)
    _require(len({_id(row["id"]) for row in rows}) == total)
    return rows


def _run(request: Dispatch, read: Read) -> train.Run:
    batch = request.batch
    path = f"{train.REPO}/{train.CALLEE}@{batch.base}"
    for row in (read.attempt, read.latest):
        for repo in (row["repository"], row["head_repository"]):
            _require(_id(repo["id"]) == REPOSITORY_ID and repo["full_name"] == train.REPO)
        _require(
            _id(row["id"]) == batch.run_id
            and _id(row["run_attempt"]) == 1
            and _id(row["workflow_id"]) == WORKFLOW_ID == batch.workflow_id
            and row["path"] == train.CALLER
            and row["head_sha"] == batch.base
            and row["head_branch"] == "main"
            and row["event"] == "workflow_dispatch"
            and row["status"] == "completed"
            and row["conclusion"] == "success"
            and type(row["referenced_workflows"]) is list
        )
        # GitHub pins the path to a commit and reports the branch in a separate field.
        (callee,) = (
            w
            for w in row["referenced_workflows"]
            if w["path"].partition("@")[0].endswith("/" + train.CALLEE)
        )
        _require(
            callee["path"] == path
            and callee["ref"] == train.MAIN
            and callee["sha"] == request.workflow_sha == batch.base
        )
    run = read.attempt
    return train.Run(
        train.REPO,
        run["path"],
        run["workflow_id"],
        request.workflow_sha,
        train.REPO,
        train.CALLEE,
        callee["sha"],
        run["head_sha"],
        run["head_branch"],
        run["event"],
        run["id"],
        run["run_attempt"],
        run["status"],
        run["conclusion"],
        request.pulls,
        request.separately,
        request.full_prefix,
    )


_ROLE = {
    "linux": "linux",
    "report": "report",
    "windows / plan": "windows/plan",
    "windows / shard (1)": "windows/1",
    "windows / shard (2)": "windows/2",
    "windows / pytest": "windows/pytest",
    "e2e": "e2e",
    "e2e / Playwright shard 1/2": "e2e/1",
    "e2e / Playwright shard 2/2": "e2e/2",
    "e2e / playwright": "e2e",
}
_PREPARE = (
    "Require the main candidate caller",
    "Verify cumulative trees on trusted main",
    "Check out the verified prefix",
    "Save the prefix checkout identity",
)
_STEPS = {
    "test": (
        *_PREPARE,
        "Decide what to check",
        "Install frontend dependencies",
        "Install coscribe",
        "Build Microsoft's schema check",
        "Checks",
    ),
    "desktop": (*_PREPARE, "Run npm ci", "Run npm run typecheck", "Run npm run test:browser"),
    "pdf-without-langgraph": (*_PREPARE, "Run the fixed PDF job without a graph executor"),
    "linux": ("Select tests for the entire prefix", "Test the merged tree"),
    "windows/plan": ("Decide what to check",),
    "windows/1": ("Tests",),
    "windows/2": ("Tests",),
    "windows/pytest": ("Require every Windows shard",),
    "e2e": ('Run test "success" = success',),
    "e2e/1": ("Specs",),
    "e2e/2": ("Specs",),
    "report": ("Put the result on the head commits",),
}


def _job(row: Row, roles: dict[str, str], planner_step: str) -> train.Job:
    name = row["name"]
    if name == "plan":
        through, lane, skipped = "", "plan", False
    else:
        match = re.fullmatch(r"Through PR ([1-9][0-9]*) / (.+)", name)
        if not match:
            raise ValueError("unknown candidate job")
        through, label = match.groups()
        lane, skipped = roles[label], label == "e2e"
    if skipped:
        _require(row["conclusion"] == "skipped" and row["steps"] in (None, []))
    else:
        required = (planner_step,) if lane == "plan" else _STEPS[lane]
        steps = row["steps"]
        _require(
            row["conclusion"] == "success"
            and type(steps) is list
            and steps
            and all(
                type(s["name"]) is str
                and s["name"]
                and s["status"] == "completed"
                and s["conclusion"] in ("success", "skipped")
                for s in steps
            )
            and [(s["name"], s["conclusion"]) for s in steps if s["name"] in required]
            == [(key, "success") for key in required]
        )
    url = row["check_run_url"]
    check = _id(int(url.rsplit("/", 1)[-1]))
    _require(url == f"{API}/check-runs/{check}")
    return train.Job(
        through,
        lane,
        check,
        row["run_id"],
        row["run_attempt"],
        row["head_sha"],
        row["status"],
        row["conclusion"],
    )


def _archive(blob: bytes, receipt: train.Receipt) -> None:
    # Never extract candidate files. Check length before decompressing a single member.
    _require(type(blob) is bytes and 0 < len(blob) <= 1024 * 1024)
    _require(receipt.digest == "sha256:" + hashlib.sha256(blob).hexdigest())
    raw = _canonical(dict(check=receipt.check_id, lane=receipt.lane, plan=json.loads(receipt.plan)))
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        (info,) = archive.infolist()
        _require(
            info.orig_filename == "prefix.json"
            and info.file_size == len(raw)
            and info.compress_type in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
            and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
            and archive.read(info) == raw
        )


def _artifacts(batch: train.Plan, read: Read) -> tuple[train.Artifact, ...]:
    expected = {r.artifact_id: r for r in batch.verified}
    _require(set(map(_id, read.archives)) == set(expected))
    result = []
    for row in _pages(batch.run_id, read.artifacts, "artifacts"):
        link, key = row["workflow_run"], row["id"]
        _require(
            _id(link["repository_id"]) == _id(link["head_repository_id"]) == REPOSITORY_ID
            and type(row["name"]) is str
            and row["name"]
            and link["head_branch"] == "main"
            and link["head_sha"] == batch.base
            and _id(link["id"]) == batch.run_id
        )
        if not row["name"].startswith("prefix-"):
            continue
        receipt = expected.pop(key)
        blob = read.archives[key]
        _require(
            datetime.fromisoformat(row["created_at"])
            <= read.observed_at
            < datetime.fromisoformat(row["expires_at"])
            and read.observed_at.tzinfo
        )
        _require(_id(row["size_in_bytes"]) == len(blob) and row["digest"] == receipt.digest)
        _archive(blob, receipt)
        result.append(
            train.Artifact(
                row["name"], key, link["id"], link["head_sha"], row["digest"], row["expired"]
            )
        )
    _require(not expected)
    return tuple(result)


def diagnose(
    request: Dispatch, ledger: Ledger, read: Read, push: train.Push, *, enabled: bool = False
) -> train.Decision:
    """Recheck one push against a pre-merge T1 snapshot. Ordinary CI always runs."""
    if enabled is not True:
        return train.Decision("FULL_REQUIRED", "diagnostic disabled")
    try:
        batch = request.batch
        _require(
            batch.landed == ()
            and all(
                type(v) is tuple
                for v in (
                    batch.prefixes,
                    batch.inputs,
                    *batch.inputs,
                    batch.verified,
                    push.history,
                )
            )
            and ledger.dispatch_digest == fingerprint(request)
            and request.scopes == ("code",) * len(batch.prefixes)
            and re.fullmatch("[a-zA-Z0-9_-]+(?: [a-zA-Z0-9_-]+)*", request.full_job)
        )
        run = _run(request, read)
        roles = {**_ROLE, **{f"{request.full_job} / {lane}": lane for lane in train.LANES}}
        rows = _pages(batch.run_id, read.jobs, "jobs")
        bindings = tuple(sorted((r["name"], r["id"], r["check_run_url"]) for r in rows))
        jobs = tuple(_job(row, roles, request.planner_step) for row in rows)
        _require(bindings == request.bindings)
        artifacts = _artifacts(batch, read)
        evidence = train.Evidence(run, ledger.active_run_id, jobs, artifacts, all_pages=True)
        return train.decide_main_check(
            replace(batch, landed=ledger.landed), evidence, push, enabled=True
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OSError,
        RuntimeError,
        zipfile.BadZipFile,
        zlib.error,
    ):
        return train.Decision("FULL_REQUIRED", "invalid or incomplete authenticated evidence")
