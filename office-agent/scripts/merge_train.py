"""Compare a verified pre-merge batch with one actual main push, offline.

The trusted planner retains the plan and accepted squash IDs outside the candidate.
Only a trusted reader, after T1 verify_batch succeeds on the original main, may
project its verified checkout records into Receipt. It must independently read
fresh Actions and Git data for Evidence and Push. Never deserialize these objects
from candidate output. This module has no reader, caller or authority to skip CI.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal, NamedTuple

REPO = "OICWS/Coscribe"
MAIN = "refs/heads/main"
CALLER = ".github/workflows/merge-candidate.yml"
CALLEE = ".github/workflows/office-agent-ci.yml"
LANES = ("test", "desktop", "pdf-without-langgraph")
# Pin the input contract, so a renamed or substituted control needs review.
INPUTS = {
    CALLER,
    CALLEE,
    ".github/actions/openxml-check/action.yml",
    "office-agent/scripts/check.sh",
    "office-agent/pyproject.toml",
    "office-agent/uv.lock",
    "office-agent/frontend/package-lock.json",
    "office-agent-desktop/package-lock.json",
    "office-agent/scripts/openxml_check/packages.lock.json",
    "office-agent/evals/fidelity/tasks.toml",
}
SHA = re.compile("[0-9a-f]{40}")


class Decision(NamedTuple):
    outcome: Literal["MATCH", "FULL_REQUIRED", "STOP"]
    reason: str


@dataclass(frozen=True)
class Prefix:
    number: str
    head: str
    tree: str
    e2e: bool  # Cumulative, as in merge_candidate.plan(separately=True).


@dataclass(frozen=True)
class Plan:
    base: str
    base_tree: str
    prefixes: tuple[Prefix, ...]
    inputs: tuple[tuple[str, str], ...]  # T1's pinned path and blob ID pairs.
    workflow_id: int
    run_id: int
    landed: tuple[str, ...]  # Actual squash commits already accepted, oldest first.
    verified: tuple[Receipt, ...]  # Retained before merging, never sourced from the push.


@dataclass(frozen=True)
class Squash:
    number: str
    head: str
    commit: str
    parents: tuple[str, ...]
    tree: str


@dataclass(frozen=True)
class Push:
    repository: str
    event: str
    ref: str
    before: str
    after: str
    live_main: str
    history: tuple[Squash, ...]
    remaining_heads: tuple[tuple[str, str], ...]  # Re-read live PR numbers and heads.
    # The reader must classify each diff separately, including changes later undone.
    # Only ordinary code qualifies. The CI controls include this verifier and its tests.
    scopes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Receipt:
    plan: str  # Exact canonical plan from the verified checkout, never a green flag.
    lane: str
    check_id: int
    artifact_id: int
    digest: str


@dataclass(frozen=True)
class Run:
    repository: str
    path: str
    workflow_id: int
    workflow_sha: str
    callee_repository: str
    callee_path: str
    callee_sha: str
    head_sha: str
    branch: str
    event: str
    run_id: int
    attempt: int
    status: str
    conclusion: str
    # Normalized inputs retained by the trusted dispatcher for this attempt.
    pulls: tuple[str, ...]
    separately: bool
    full_prefix: bool


@dataclass(frozen=True)
class Job:
    through: str
    lane: str
    check_id: int
    run_id: int
    attempt: int
    head_sha: str
    status: str
    conclusion: str


@dataclass(frozen=True)
class Artifact:
    name: str
    artifact_id: int
    run_id: int
    head_sha: str
    digest: str  # Authenticated metadata checked against the original ZIP bytes.
    expired: bool


@dataclass(frozen=True)
class Evidence:
    run: Run
    active_run_id: int  # Current train from the merger, independently of the receipt.
    jobs: tuple[Job, ...]
    artifacts: tuple[Artifact, ...]  # All prefix artifacts, excluding unrelated reports.
    all_pages: bool = False


def _positive(*values: int) -> bool:
    return all(type(v) is int and v > 0 for v in values)


def _sha(value: str) -> bool:
    return bool(SHA.fullmatch(value)) and value != "0" * 40


def _valid_plan(plan: Plan) -> bool:
    if type(plan.landed) is not tuple:
        return False
    numbers = {p.number for p in plan.prefixes}
    inputs = dict(plan.inputs)
    if not (
        _positive(plan.workflow_id, plan.run_id)
        and _sha(plan.base)
        and _sha(plan.base_tree)
        and len(numbers) == len(plan.prefixes) > 0
        and all(re.fullmatch("[1-9][0-9]*", n) for n in numbers)
        and len(inputs) == len(plan.inputs)
        and inputs.keys() == INPUTS
        and all(_sha(blob) for blob in inputs.values())
        and all(_sha(commit) for commit in plan.landed)
    ):
        return False
    prior, browser = plan.base_tree, False
    for p in plan.prefixes:
        if not (_sha(p.head) and _sha(p.tree) and p.tree != prior and type(p.e2e) is bool):
            return False
        if browser and not p.e2e:
            return False
        prior, browser = p.tree, p.e2e
    return True


def _matches_history(plan: Plan, push: Push) -> bool:
    # Equal trees cannot identify an intervening commit or a replayed earlier push.
    commits = (*plan.landed, push.after)
    if not (
        len(push.history) == len(commits) <= len(plan.prefixes)
        and len({plan.base, *commits}) == len(commits) + 1
        and push.live_main == push.after
        and push.before == (plan.landed[-1] if plan.landed else plan.base)
    ):
        return False
    parent = plan.base
    for i, actual in enumerate(push.history):
        prefix = plan.prefixes[i]
        expected = Squash(prefix.number, prefix.head, commits[i], (parent,), prefix.tree)
        if actual != expected:
            return False
        parent = actual.commit
    return push.remaining_heads == tuple((p.number, p.head) for p in plan.prefixes[len(commits) :])


def _matches_run(plan: Plan, evidence: Evidence) -> bool:
    run = evidence.run
    return (
        evidence.all_pages is True
        and _positive(evidence.active_run_id, run.workflow_id, run.run_id, run.attempt)
        and evidence.active_run_id == plan.run_id
        and run.repository == run.callee_repository == REPO
        and run.path == CALLER
        and run.callee_path == CALLEE
        and run.workflow_id == plan.workflow_id
        and run.head_sha == run.workflow_sha == run.callee_sha == plan.base
        and run.branch == "main"
        and run.event == "workflow_dispatch"
        and run.pulls == tuple(p.number for p in plan.prefixes)
        and run.separately is True
        and run.full_prefix is True
        and (run.run_id, run.attempt) == (plan.run_id, 1)
        and run.status == "completed"
        and run.conclusion == "success"
    )


def _jobs(plan: Plan, jobs: tuple[Job, ...]) -> dict[tuple[str, str], int]:
    # Normalized keys include the existing selected Linux job. A dispatcher must
    # not substitute its aggregate result for a missing shard or conditional lane.
    required = {("", "plan"): "success"}
    for p in plan.prefixes:
        for name in (
            *LANES,
            "linux",
            "windows/plan",
            "windows/1",
            "windows/2",
            "windows/pytest",
            "report",
        ):
            required[p.number, name] = "success"
        required[p.number, "e2e"] = "success" if p.e2e else "skipped"
        if p.e2e:
            for name in ("e2e/1", "e2e/2"):
                required[p.number, name] = "success"
    result = {}
    for job in jobs:
        key = (job.through, job.lane)
        if not (
            _positive(job.check_id, job.run_id, job.attempt)
            and job.status == "completed"
            and (job.run_id, job.attempt, job.head_sha) == (plan.run_id, 1, plan.base)
            and key in required
            and required.pop(key) == job.conclusion
        ):
            return {}
        result[key] = job.check_id
    return result if not required and len(set(result.values())) == len(result) else {}


def _matches_receipts(plan: Plan, evidence: Evidence, checks: dict[tuple[str, str], int]) -> bool:
    # Compare T1's canonical plan as bytes-equivalent text. Parsing the supplied
    # string into a dict would silently collapse repeated keys.
    want = {}
    trees, heads = [plan.base_tree], []
    for p in plan.prefixes:
        trees.append(p.tree)
        heads.append(f"{p.number}:{p.head}")
        canonical = json.dumps(
            dict(
                base=plan.base,
                trees=trees,
                inputs=dict(plan.inputs),
                run=str(plan.run_id),
                attempt="1",
                through=p.number,
                heads=" ".join(heads),
                caller=f"{REPO}/{CALLER}@{MAIN}",
                workflow=CALLEE,
            ),
            sort_keys=True,
            separators=(",", ":"),
        )
        for lane in LANES:
            name = f"prefix-{plan.run_id}-1-{p.number}-{lane}"
            want[checks[p.number, lane]] = (canonical, lane, name)
    artifacts = {a.artifact_id: a for a in evidence.artifacts}
    if len(artifacts) != len(evidence.artifacts) or len(artifacts) != len(want):
        return False
    if len({a.digest for a in evidence.artifacts}) != len(artifacts):
        return False
    for receipt in plan.verified:
        artifact = artifacts.pop(receipt.artifact_id, None)
        if not (
            artifact
            and _positive(
                receipt.check_id, receipt.artifact_id, artifact.artifact_id, artifact.run_id
            )
            and artifact.run_id == plan.run_id
            and artifact.head_sha == plan.base
            and artifact.expired is False
            and re.fullmatch("sha256:[0-9a-f]{64}", artifact.digest)
            and artifact.digest == receipt.digest
            and want.pop(receipt.check_id, None) == (receipt.plan, receipt.lane, artifact.name)
        ):
            return False
    return not want and not artifacts


def check_prefix(plan: Plan, evidence: Evidence, actual: Push) -> Decision:
    """STOP invalidates the remaining train. Every outcome retains ordinary main CI."""
    try:
        if (actual.repository, actual.event, actual.ref) != (REPO, "push", MAIN):
            return Decision("FULL_REQUIRED", "outside main push")
        if actual.scopes != ("code",) * len(actual.history) or not _valid_plan(plan):
            return Decision("FULL_REQUIRED", "unknown scope, changed controls or invalid plan")
        if not all(_sha(s) for s in (actual.before, actual.after, actual.live_main)):
            return Decision("FULL_REQUIRED", "missing main identity")
        if not _matches_history(plan, actual):
            return Decision("STOP", "unexpected squash, head, order, parent or tree")
        if not _matches_run(plan, evidence):
            return Decision("FULL_REQUIRED", "untrusted or stale run")
        checks = _jobs(plan, evidence.jobs)
        if not checks or not _matches_receipts(plan, evidence, checks):
            return Decision("FULL_REQUIRED", "incomplete or mismatched jobs and receipts")
    except (AttributeError, TypeError, ValueError):
        return Decision("FULL_REQUIRED", "malformed projection")
    return Decision("MATCH", "advisory only")


def decide_main_check(
    plan: Plan | None, evidence: Evidence | None, actual: Push | None, *, enabled: bool = False
) -> Decision:
    """Default off. Even a match says nothing about runtime equivalence or merge authority."""
    if enabled is not True or plan is None or evidence is None or actual is None:
        return Decision("FULL_REQUIRED", "disabled or missing evidence")
    return check_prefix(plan, evidence, actual)
