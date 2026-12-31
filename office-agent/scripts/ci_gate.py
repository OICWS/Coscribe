"""Whether a pull request may use CI now: the shared AI limit, and the queue.

    python scripts/ci_gate.py queue       # before you push: exit 1 while the queue is backed up
    python scripts/ci_gate.py pr <number> # the first step of the `test` job: both checks
    python scripts/ci_gate.py rerun       # ci-room.yml: start again what was turned away

GitHub limits how many jobs run at a time for the whole account, and several agents share it.
Without a limit a few minutes of pull requests filled the queue for a day (decision 0092).
Needs only `gh` and the standard library: it runs before anything is installed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_WAITING = 100
STEP = "Room for this pull request in the queue"
HUMAN = re.compile(r"^contributor:[ \t]*human[ \t]*\r?$", re.IGNORECASE | re.MULTILINE)


def _api(path: str) -> Any:
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{{owner}}/{{repo}}/{path}"]))


def waiting() -> int:
    """Workflow runs waiting for a runner, or for an older run of their group."""
    return sum(
        int(_api(f"actions/runs?status={status}&per_page=1")["total_count"])
        for status in ("queued", "pending")
    )


def counts_towards_limit(pull: dict[str, Any]) -> bool:
    """Count every open PR except a bot or a declared human contributor."""
    return pull["user"]["type"] != "Bot" and not HUMAN.search(pull["body"] or "")


def ahead(number: int, pulls: list[dict[str, Any]]) -> list[int]:
    """The older AI pull requests when they already fill the repository's room."""
    this = next((pull for pull in pulls if pull["number"] == number), None)
    if this is None or not counts_towards_limit(this):
        return []
    older = sorted(
        pull["number"]
        for pull in pulls
        if pull["number"] < number and counts_towards_limit(pull)
    )
    return older if len(older) >= _max_open() else []


def open_pulls() -> list[dict[str, Any]]:
    pulls: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = _api(f"pulls?state=open&per_page=100&page={page}")
        pulls += batch
        if len(batch) < 100:
            return pulls
        page += 1


def policy() -> dict[str, Any]:
    return tomllib.loads(Path(__file__).with_name("pr_labels.toml").read_text(encoding="utf-8"))


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _max_open() -> int:
    default = int(policy()["max_open"])
    # The maintainer approved one local day only. A rerun can use this checkout
    # long after that day, so check the UTC clock on each admission decision.
    try:
        now = _utc_now()
    except (OSError, OverflowError, ValueError):
        return default
    if (
        default == 8
        and type(now) is datetime
        and now.tzinfo is UTC
        and datetime(2026, 12, 31, 7, tzinfo=UTC) <= now < datetime(2027, 1, 1, 7, tzinfo=UTC)
    ):
        return 12
    return default


def rerun() -> int:
    """Run the turned-away jobs again, oldest pull request first, while the queue has room."""
    room = MAX_WAITING - waiting()
    if room <= 0:
        print("The queue is still backed up.")
        return 0
    pulls = open_pulls()
    for pull in sorted(pulls, key=lambda pull: int(pull["number"])):
        if room <= 0:
            break
        if ahead(pull["number"], pulls):
            continue
        # Asked per head: in one list of failures, newer ones would push an old one out of reach.
        runs = _api(
            "actions/workflows/office-agent-ci.yml/runs?event=pull_request&per_page=1"
            f"&head_sha={pull['head']['sha']}"
        )["workflow_runs"]
        if not runs or runs[0]["conclusion"] != "failure":
            continue
        run_id = runs[0]["id"]
        jobs = _api(f"actions/runs/{run_id}/jobs?per_page=100")["jobs"]
        steps = [step for job in jobs for step in job["steps"]]
        if any(step["name"] == STEP and step["conclusion"] == "failure" for step in steps):
            # A run keeps the limits of the commit it started from, so it can refuse what `main`
            # allows. Its end starts this script again: without this stop, that never ends.
            if runs[0]["run_attempt"] > 1:
                print(f"#{pull['number']} was turned away twice. Merge main into it to start it.")
                continue
            path = f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}/rerun-failed-jobs"
            subprocess.run(["gh", "api", "-X", "POST", path], check=True)
            print(f"Started #{pull['number']} again.")
            room -= 1
    return 0


def main(argv: list[str]) -> int:
    if argv[0] == "rerun":
        return rerun()
    failed = False
    if argv[0] == "pr":
        older = ahead(int(argv[1]), open_pulls())
        if older:
            failed = True
            print(
                f"{len(older)} older AI pull requests are open, and the repository may have "
                f"{_max_open()}: {', '.join(f'#{n}' for n in older)}. Finish or close one of "
                "them, then it starts again by itself."
            )
    count = waiting()
    # Someone chose to run it again, such as the merger for an accepted pull request: merging is
    # what empties the queue, so the brake never holds that back.
    chosen = argv[0] == "pr" and int(os.environ.get("GITHUB_RUN_ATTEMPT", "1")) > 1
    if count > MAX_WAITING and not chosen:
        failed = True
        print(
            f"{count} runs are waiting, more than {MAX_WAITING}. Push nothing for now: answer "
            "reviews and merge what is green."
            + (
                " Nothing was tested. This job starts again by itself once there is room. The "
                "merger may run it again now for an accepted pull request."
                if argv[0] == "pr"
                else ""
            )
        )
    if not failed:
        print(f"This may run: {count} runs are waiting.")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
