"""Plan an ordered batch on main and construct each prefix in a disposable Actions checkout."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

# What the browser tests cover: a candidate that changes one of these runs e2e.yml too.
E2E_PATHS = (
    ".github/workflows/e2e.yml",
    "office-agent/frontend/src/*",
    "office-agent/frontend/tests/e2e/*",
    "office-agent/scripts/stub_llm.py",
    "office-agent/src/coscribe/conversation/*",
    "office-agent/src/coscribe/tools/office/*",
    "office-agent/src/coscribe/web/*",
    "office-agent/src/coscribe/workflows/*",
)


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def needs_e2e(number: int, changed: int) -> bool:
    """Whether it changes what the browser tests cover, or too much for the API to list."""
    names: set[str] = set()
    listed = 0
    for page in range(1, 31):
        files = json.loads(
            subprocess.check_output(
                [
                    "gh",
                    "api",
                    f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100&page={page}",
                ]
            )
        )
        listed += len(files)
        names.update(file["filename"] for file in files)
        names.update(file.get("previous_filename", "") for file in files)
        if len(files) < 100:
            break
    return listed < changed or any(fnmatchcase(n, p) for n in names for p in E2E_PATHS)


def plan(requested: str, separately: bool = False) -> list[dict[str, Any]]:
    """Pin all heads before the first test. Only numbers and full git IDs cross jobs.

    One candidate holds every pull request and reports to each. `separately` tests a candidate per
    pull request, on top of the earlier ones, to find the one that breaks a group.
    """
    numbers = requested.split()
    if not numbers or not all(n.isascii() and n.isdecimal() and int(n) for n in numbers):
        raise ValueError("Supply space-separated pull request numbers")
    if len(set(map(int, numbers))) != len(numbers):
        raise ValueError("A pull request may appear only once")
    batch = []
    heads = []
    e2e = False
    for number in numbers:
        pr = json.loads(
            subprocess.check_output(["gh", "api", f"repos/{{owner}}/{{repo}}/pulls/{int(number)}"])
        )
        if pr["state"] != "open" or pr["base"]["ref"] != "main":
            raise ValueError(f"#{number} must be open against main")
        heads.append(f"{number}:{pr['head']['sha']}")
        # Once an earlier pull request needs them, every later one is tested on top of its change.
        e2e = e2e or needs_e2e(int(number), pr["changed_files"])
        batch.append(
            {"through": number, "heads": " ".join(heads), "e2e": e2e, "report": pr["head"]["sha"]}
        )
    if separately:
        return batch
    shas = " ".join(entry["report"] for entry in batch)
    return [{**batch[-1], "report": shas}]


def candidate(base: str, heads: str) -> str:
    """Simulate GitHub squash merges. A synthetic commit has only the prior base as parent."""
    current = base
    for entry in heads.split():
        number, sha = entry.split(":")
        tree = git("merge-tree", "--write-tree", current, sha).splitlines()[0]
        current = git("commit-tree", tree, "-p", current, "-m", f"Candidate #{number}")
    return current


def fetch_heads(heads: str) -> None:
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


def prepare(base: str, heads: str) -> None:
    fetch_heads(heads)
    commit = candidate(base, heads)
    parent = git("rev-parse", f"{commit}^1^{{tree}}")
    tree = git("rev-parse", f"{commit}^{{tree}}")
    evidence = (
        f"Base `{base}`\n\nOrdered heads `{heads}`\n\n"
        f"Expected main tree before this merge `{parent}`\n\nCandidate tree `{tree}`\n\n"
        "Main's tree after each merge, oldest first:\n\n"
        + git("log", "--reverse", "--format=- %s: `%T`", f"{base}..{commit}")
        + "\n"
    )
    print(evidence)
    Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(evidence, encoding="utf-8")
    Path(os.environ["GITHUB_OUTPUT"]).write_text(f"commit={commit}\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        print("batch=" + json.dumps(plan(sys.argv[2], sys.argv[3] == "true")))
    else:
        prepare(os.environ["GITHUB_SHA"], os.environ["HEADS"])
