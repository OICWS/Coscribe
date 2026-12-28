"""A pull request names its task, and no other open one works on the same task.

    python -m scripts.pr_task <number>      # from office-agent/

The coordinator gives every task an ID (docs/coordination.md, "The Plan issue"). `## Issue` holds
`Task: 49-3` (several with commas), `Task: M4` for recurring maintenance or `Fixes bug N in #R` for
a defect. Without one it says `none: <why>`. People (`Contributor: human`) and bots are exempt. When
two open pull requests name the same task the older one keeps it. `required_from` in pr_labels.toml
says from when a problem fails the check; before that it is only reported.
"""

from __future__ import annotations

import re
import sys
from typing import Any

from scripts import ci_gate, pr_format

TASK_LINE = re.compile(
    r"^[ \t]*[-*]?[ \t]*task:[ \t]*(.*?)\.?[ \t]*\r?$", re.IGNORECASE | re.MULTILINE
)
TASK_ID = re.compile(r"\d+-\d+[a-z]?|M\d+", re.IGNORECASE)
BUG = re.compile(
    r"\bfixes bugs?[ \t]+(\d+(?:(?:[ \t]*,[ \t]*|[ \t]+and[ \t]+)\d+)*)[ \t]+in[ \t]+#\d+",
    re.IGNORECASE,
)
NONE = re.compile(r"^[ \t]*none:[ \t]*\S", re.IGNORECASE | re.MULTILINE)


def tasks(body: str) -> tuple[set[str], list[str]]:
    """The task IDs a description names, and what stands on a `Task:` line without being one."""
    found: set[str] = set()
    wrong: list[str] = []
    issue = pr_format.sections(body).get("issue", "")
    for line in TASK_LINE.findall(issue):
        for part in re.split(r"[,\s]+", line.strip()):
            if TASK_ID.fullmatch(part):
                found.add(part.upper())
            else:
                wrong.append(part)
    for numbers in BUG.findall(pr_format.COMMENT.sub("", body)):
        found.update(f"bug {n}" for n in re.findall(r"\d+", numbers))
    return found, wrong


def problems(number: int, pulls: list[dict[str, Any]]) -> list[str]:
    this = next((pull for pull in pulls if pull["number"] == number), None)
    if this is None or this["user"]["type"] == "Bot":
        return []
    body = this["body"] or ""
    if ci_gate.HUMAN.search(body):
        return []
    mine, wrong = tasks(body)
    found = [f"`{part}` is not a task ID such as `49-3` or `M4`." for part in wrong]
    if not mine and not wrong and not NONE.search(pr_format.sections(body).get("issue", "")):
        found.append(
            "`## Issue` names no task: write `Task: <ID>`, `Fixes bug N in #<register>` or, for a "
            "small change, `none: <why>`. The coordinator assigns tasks."
        )
    for pull in sorted(pulls, key=lambda pull: int(pull["number"])):
        if pull["number"] >= number:
            break
        for task in sorted(mine & tasks(pull["body"] or "")[0]):
            found.append(
                f"#{pull['number']} is open for {task} already. Ask the coordinator who does it."
            )
    return found


def main(argv: list[str]) -> int:
    number = int(argv[0])
    pulls = ci_gate.open_pulls()
    found = problems(number, pulls)
    if not found:
        print("The pull request names its task, or needs none.")
        return 0
    start = ci_gate.policy()["tasks"]["required_from"]
    created = next(pull["created_at"] for pull in pulls if pull["number"] == number)
    required = bool(start) and created >= start
    for item in found:
        print(f"::{'error' if required else 'notice'}::{item}")
    print('How tasks are assigned: docs/workflow.md, "How to join".')
    return int(required)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
