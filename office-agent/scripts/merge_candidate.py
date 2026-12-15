"""Plan an ordered batch on main and construct each prefix in a disposable Actions checkout."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def plan(requested: str) -> list[dict[str, str]]:
    """Pin all heads before the first test. Only numbers and full git IDs cross jobs."""
    numbers = requested.split()
    if not numbers or not all(n.isascii() and n.isdecimal() and int(n) for n in numbers):
        raise ValueError("Supply space-separated pull request numbers")
    if len(set(map(int, numbers))) != len(numbers):
        raise ValueError("A pull request may appear only once")
    batch = []
    heads = []
    for number in numbers:
        pr = json.loads(
            subprocess.check_output(["gh", "api", f"repos/{{owner}}/{{repo}}/pulls/{int(number)}"])
        )
        if pr["state"] != "open" or pr["base"]["ref"] != "main":
            raise ValueError(f"#{number} must be open against main")
        heads.append(f"{number}:{pr['head']['sha']}")
        batch.append({"through": number, "heads": " ".join(heads)})
    return batch


def candidate(base: str, heads: str) -> str:
    """Simulate GitHub squash merges. A synthetic commit has only the prior base as parent."""
    current = base
    for entry in heads.split():
        number, sha = entry.split(":")
        tree = git("merge-tree", "--write-tree", current, sha).splitlines()[0]
        current = git("commit-tree", tree, "-p", current, "-m", f"Candidate #{number}")
    return current


def prepare(base: str, heads: str) -> None:
    for entry in heads.split():
        number, sha = entry.split(":")
        git(
            "-c",
            "credential.helper=!gh auth git-credential",
            "fetch",
            "--no-tags",
            "origin",
            f"refs/pull/{int(number)}/head",
        )
        if git("rev-parse", "FETCH_HEAD") != sha:
            raise ValueError(f"#{number} changed. Restart the batch.")
    commit = candidate(base, heads)
    parent = git("rev-parse", f"{commit}^1^{{tree}}")
    tree = git("rev-parse", f"{commit}^{{tree}}")
    evidence = (
        f"Base `{base}`\n\nOrdered heads `{heads}`\n\n"
        f"Expected main tree before this merge `{parent}`\n\nCandidate tree `{tree}`\n"
    )
    print(evidence)
    Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(evidence, encoding="utf-8")
    Path(os.environ["GITHUB_OUTPUT"]).write_text(f"commit={commit}\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        print("batch=" + json.dumps(plan(sys.argv[2])))
    else:
        prepare(os.environ["GITHUB_SHA"], os.environ["HEADS"])
