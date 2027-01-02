"""Whether the merger may dispatch or merge now: every commit on `main` has an accounted-for run.

    python office-agent/scripts/main_gate.py   # before a dispatch or merge; only reads
    main_gate.py --record                      # the `Main gate` workflow
    main_gate.py --settle SHA --by LATER       # that workflow, when dispatched

Merging does not wait for `main`'s own runs (decision 0110), so this keeps the list of those not
finished. The list is on GitHub, as commit statuses, so it outlives the merger's session: `main-run`
on a commit holds its run and last known state, `main-checkpoint` marks the commit up to
which everything is settled. Each call walks from `main` back to the checkpoint, however many
commits that is. Only the workflow writes, because the merger's own GitHub access may not allow it.
The merger's call reads the records and each run itself, so a late or lost record hides nothing.

Exit 0: go on; unfinished runs are fine. Exit 1: a run failed, only its fix may merge. Exit 2: hold,
because a run is missing, cancelled or unreadable. Nothing unknown counts as good. With --record or
--settle, exit 0 only means that it was written.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

REPO = "repos/OICWS/Coscribe"
WORKFLOW = ".github/workflows/office-agent-ci.yml"
RUN, CHECKPOINT = "main-run", "main-checkpoint"
SHA = re.compile(r"[0-9a-f]{40}")
FAILED = {"failure", "timed_out", "startup_failure"}
UNFINISHED = {"queued", "in_progress", "waiting", "pending", "requested"}
# The commit before this gate, whose run passed. Without a checkpoint everything after it is
# tracked, so nobody has to say where to begin and a lost checkpoint skips nothing.
START = "bf99020342ff076f682350b9df9abda6a0e5b6a7"
GO, RED, HOLD = 0, 1, 2

# (path, fields to post or None to read) -> the parsed answer
Api = Callable[[str, dict[str, str] | None], Any]


class Unsure(Exception):
    """The state cannot be established."""


@dataclass
class Commit:
    sha: str
    state: str  # the commit status: success, pending, failure or error (unknown)
    why: str
    url: str = ""
    missing: bool = False


def gh(path: str, fields: dict[str, str] | None = None) -> Any:
    args = ["gh", "api", path]
    for name, value in (fields or {}).items():
        args += ["-f", f"{name}={value}"]
    return json.loads(subprocess.check_output(args, text=True, encoding="utf-8"))


def tip(api: Api) -> str:
    sha = api(f"{REPO}/git/ref/heads/main", None)["object"]["sha"]
    if not SHA.fullmatch(sha):
        raise Unsure("main has no readable commit")
    return str(sha)


def recorded(api: Api, sha: str) -> dict[str, dict[str, Any]]:
    answer = api(f"{REPO}/commits/{sha}/status?per_page=100", None)
    return {status["context"]: status for status in answer["statuses"]}


def judge(sha: str, answer: dict[str, Any], before: dict[str, Any] | None) -> Commit:
    """What is known about one commit; `before` is its recorded `main-run`."""
    was = before["state"] if before else ""
    if before and was == "success":
        return Commit(sha, "success", before["description"] or "", before["target_url"] or "")
    runs = answer["workflow_runs"]
    url = (before or {}).get("target_url") or ""
    # A failure seen once stays one until a run passes, even if its run is gone or runs again.
    unknown = "failure" if was == "failure" else "error"
    if not runs and answer["total_count"] == 0:
        return Commit(sha, unknown, "no run found", url, missing=True)
    if answer["total_count"] != 1 or len(runs) != 1:
        return Commit(sha, unknown, "more than one run", url)
    run = runs[0]
    url = run["html_url"]
    identity = (run["event"], run["head_branch"], run["head_sha"], run["path"])
    if identity != ("push", "main", sha, WORKFLOW):
        return Commit(sha, unknown, "the run is not this commit's", url)
    attempt, conclusion = run["run_attempt"], run["conclusion"]
    if run["status"] == "completed":
        if conclusion == "success":
            return Commit(sha, "success", f"passed on attempt {attempt}", url)
        if conclusion in FAILED:
            return Commit(sha, "failure", f"{conclusion} on attempt {attempt}", url)
        return Commit(sha, unknown, f"ended as {conclusion}", url)
    if run["status"] not in UNFINISHED:
        return Commit(sha, unknown, f"unknown status {run['status']}", url)
    if was == "failure" or attempt != 1:
        return Commit(sha, unknown, f"attempt {attempt} is running after an earlier one", url)
    return Commit(sha, "pending", "running", url)


def history(api: Api, head: str) -> list[str]:
    """`main`'s commits, newest first, back to the checkpoint and including it."""
    found: list[str] = []
    wanted, page = head, 0
    while True:
        page += 1
        entries = api(f"{REPO}/commits?sha={head}&per_page=100&page={page}", None)
        if not entries:
            raise Unsure("main's history ends before the commit tracking starts at")
        for entry in entries:
            if entry["sha"] != wanted:
                raise Unsure(f"{wanted[:8]} is not where main's history should have it")
            found.append(wanted)
            if (
                wanted == START
                or recorded(api, wanted).get(CHECKPOINT, {}).get("state") == "success"
            ):
                return found
            wanted = entry["parents"][0]["sha"]


def look(api: Api, sha: str, record: bool) -> Commit:
    path = f"{REPO}/actions/workflows/office-agent-ci.yml/runs"
    runs = api(f"{path}?event=push&branch=main&head_sha={sha}&per_page=2", None)
    before = recorded(api, sha).get(RUN)
    commit = judge(sha, runs, before)
    now = (commit.state, commit.why, commit.url)
    if record and (
        before is None
        or now != (before["state"], before["description"] or "", before["target_url"] or "")
    ):
        post(api, commit)
    return commit


def post(api: Api, commit: Commit, context: str = RUN) -> None:
    fields = {"context": context, "state": commit.state, "description": commit.why}
    if commit.url:
        fields["target_url"] = commit.url
    api(f"{REPO}/statuses/{commit.sha}", fields)


def track(api: Api, record: bool) -> tuple[str, list[Commit]]:
    """Every commit after the checkpoint, oldest first. `record` also moves the checkpoint."""
    head = tip(api)
    commits = [look(api, sha, record) for sha in reversed(history(api, head)[:-1])]
    settled = None
    for commit in commits:
        if commit.state != "success":
            break
        settled = commit
    if record and settled:
        post(api, Commit(settled.sha, "success", "every run up to here is settled"), CHECKPOINT)
    if not record and tip(api) != head:
        raise Unsure("main moved during the check: run it again")
    return head, commits


def decide(commits: list[Commit]) -> int:
    states = {commit.state for commit in commits}
    if "failure" in states:
        return RED
    return GO if states <= {"success", "pending"} else HOLD


def check(
    api: Api, record: bool = False, wait: Callable[[float], None] = time.sleep, tries: int = 7
) -> int:
    for attempt in range(tries):
        head, commits = track(api, record)
        # GitHub needs some seconds to start a run after a merge.
        if attempt + 1 < tries and any(commit.missing for commit in commits):
            wait(10)
            continue
        break
    for commit in commits:
        if commit.state != "success":
            print(f"{commit.sha} {commit.state}: {commit.why} {commit.url}".rstrip())
    result = decide(commits)
    unfinished = sum(commit.state == "pending" for commit in commits)
    verdict = {GO: "go on", RED: "main is red, only its fix may merge", HOLD: "hold"}[result]
    print(f"main {head}: {verdict}; {unfinished} unfinished")
    return result


def settle(api: Api, sha: str, later: str) -> None:
    _, commits = track(api, record=True)
    order = [commit.sha for commit in commits]
    if sha not in order or later not in order or order.index(later) <= order.index(sha):
        raise Unsure("both must be tracked commits on main, the answering one later")
    commit, answer = commits[order.index(sha)], commits[order.index(later)]
    if commit.state not in ("failure", "error"):
        raise Unsure(f"{sha[:8]} is {commit.state}, nothing to settle")
    if answer.state != "success":
        raise Unsure(f"{later[:8]} has not passed")
    post(api, Commit(sha, "success", f"{commit.why}; answered by {later[:12]}", commit.url))


def main(argv: list[str] | None = None, api: Api = gh) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--settle", metavar="SHA")
    parser.add_argument("--by", metavar="LATER")
    args = parser.parse_args(argv)
    given = [sha for sha in (args.settle, args.by) if sha is not None]
    if bool(args.settle) != bool(args.by):
        parser.error("use --settle with --by")
    if not all(SHA.fullmatch(sha) for sha in given):
        parser.error("give full 40-digit commit IDs")
    try:
        if args.settle:
            settle(api, args.settle, args.by)
        result = check(api, record=args.record or bool(args.settle))
        return GO if args.record or args.settle else result
    except (
        Unsure,
        LookupError,
        TypeError,
        ValueError,
        OSError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"hold: {error}", file=sys.stderr)
        return HOLD


if __name__ == "__main__":
    raise SystemExit(main())
