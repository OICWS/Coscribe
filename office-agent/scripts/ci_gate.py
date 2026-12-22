"""Whether a pull request may use CI now: its agent's share of open ones, and the queue.

    python scripts/ci_gate.py queue       # before you push: exit 1 while the queue is backed up
    python scripts/ci_gate.py pr <number> # the first step of the `test` job: both checks

GitHub runs about 20 jobs at a time for the whole account, and several agents share it. Without a
limit a few minutes of pull requests filled the queue for a day (decision 0092). Needs only `gh`
and the standard library: it runs before anything is installed.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

MAX_OPEN = 5
MAX_WAITING = 100
# Pull requests opened before the limit existed finish as they are and take no agent's room.
LIMIT_STARTS = "2026-12-23T00:00:00Z"
# Except for these: the maintainer paused their new ones until the old ones are done (#1341).
OLD_ONES_COUNT = {"dots"}
HUMAN = re.compile(r"^contributor:[ \t]*human[ \t]*\r?$", re.IGNORECASE | re.MULTILINE)


def _api(path: str) -> Any:
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{{owner}}/{{repo}}/{path}"]))


def waiting() -> int:
    """Workflow runs waiting for a runner, or for an older run of their group."""
    return sum(
        int(_api(f"actions/runs?status={status}&per_page=1")["total_count"])
        for status in ("queued", "pending")
    )


def owner(pull: dict[str, Any], owners: list[str]) -> str | None:
    """Its agent's label, "" when an agent put none on it, None for a person or a bot."""
    if pull["user"]["type"] == "Bot" or HUMAN.search(pull["body"] or ""):
        return None
    names = {label["name"] for label in pull["labels"]}
    return next((name for name in owners if name in names), "")


def ahead(number: int, pulls: list[dict[str, Any]], owners: list[str]) -> tuple[str, list[int]]:
    """The agent's name and its older open pull requests, when they already fill its room."""
    this = next((pull for pull in pulls if pull["number"] == number), None)
    if this is None or this["created_at"] < LIMIT_STARTS:
        return "", []
    name = owner(this, owners)
    if name is None:
        return "", []
    older = sorted(
        pull["number"]
        for pull in pulls
        if pull["number"] < number
        and owner(pull, owners) == name
        and (pull["created_at"] >= LIMIT_STARTS or name in OLD_ONES_COUNT)
    )
    return name or "no agent's label", older if len(older) >= MAX_OPEN else []


def open_pulls() -> list[dict[str, Any]]:
    pulls: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = _api(f"pulls?state=open&per_page=100&page={page}")
        pulls += batch
        if len(batch) < 100:
            return pulls
        page += 1


def main(argv: list[str]) -> int:
    failed = False
    if argv[0] == "pr":
        policy = Path(__file__).with_name("pr_labels.toml").read_text(encoding="utf-8")
        name, older = ahead(int(argv[1]), open_pulls(), tomllib.loads(policy)["owners"])
        if older:
            failed = True
            print(
                f"{len(older)} older pull requests with {name} are open, and an agent may have "
                f"{MAX_OPEN}: {', '.join(f'#{n}' for n in older)}. Finish or close one of them, "
                "then run this job again."
            )
    count = waiting()
    if count > MAX_WAITING:
        failed = True
        print(
            f"{count} runs are waiting, more than {MAX_WAITING}. Push nothing for now: answer "
            "reviews and merge what is green."
            + (
                " Nothing was tested. Run this job again when `python scripts/ci_gate.py queue` "
                "passes."
                if argv[0] == "pr"
                else ""
            )
        )
    if not failed:
        print(f"There is room: {count} runs are waiting.")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
