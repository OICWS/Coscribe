"""Read both actual main push results; the final green cannot erase an earlier red."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections.abc import Callable
from typing import Any

WORKFLOW = ".github/workflows/office-agent-ci.yml"
REPO = "repos/OICWS/Coscribe"
SHA = r"[0-9a-f]{40}"
MARKER = re.compile(r"\[ci-pair:(" + SHA + r"):(" + SHA + r")\] \(#\d+\)$")
# A case-varied or broken hint must not silently send the coordinator down the ordinary path.
PREFIX = re.compile(r"\[ci-pair", re.IGNORECASE)


def api(path: str) -> dict[str, Any]:
    response: dict[str, Any] = json.loads(subprocess.check_output(["gh", "api", path], text=True))
    return response


def main_ref() -> str:
    ref = api(f"{REPO}/git/ref/heads/main")
    if ref["ref"] != "refs/heads/main" or ref["object"]["type"] != "commit":
        raise ValueError("Unexpected main ref.")
    sha = ref["object"]["sha"]
    if not re.fullmatch(SHA, sha):
        raise ValueError("Invalid main ref SHA.")
    return str(sha)


def commit(sha: str) -> dict[str, Any]:
    return api(f"{REPO}/git/commits/{sha}")


def pair_parent(sha: str, obj: dict[str, Any]) -> str | None:
    if obj["sha"] != sha:
        raise ValueError("Commit response does not match main.")
    message = obj["message"]
    hints = PREFIX.findall(message)
    if not hints:
        return None
    marker = MARKER.search(message.splitlines()[0])
    if len(hints) != 1 or marker is None:
        raise ValueError("Malformed, misplaced or conflicting pair marker.")
    first, tree = marker.groups()
    if first == sha or [p["sha"] for p in obj["parents"]] != [first] or obj["tree"]["sha"] != tree:
        raise ValueError("Pair marker does not match actual parent and tree.")
    return first


def fetch(sha: str) -> dict[str, Any]:
    path = (
        "repos/OICWS/Coscribe/actions/workflows/office-agent-ci.yml/runs"
        f"?event=push&branch=main&head_sha={sha}&per_page=2"
    )
    return api(path)


def status(sha: str, data: dict[str, Any]) -> str:
    runs = data["workflow_runs"]
    if data["total_count"] == 0 and not runs:
        return "waiting"
    if data["total_count"] != 1 or len(runs) != 1:
        return "unverified"
    run = runs[0]
    identity = (run["event"], run["head_branch"], run["head_sha"], run["path"])
    if identity != ("push", "main", sha, WORKFLOW):
        return "unverified"
    if type(run.get("run_attempt")) is not int or run["run_attempt"] != 1:
        return "unverified"
    if run["status"] != "completed":
        return "waiting"
    return "green" if run["conclusion"] == "success" else "blocked"


def check(first: str, final: str, read: Callable[[str], dict[str, Any]] = fetch) -> int:
    if first == final or not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (first, final)):
        raise ValueError("Expected two distinct full main squash SHAs, not PR or candidate SHAs.")
    states = []
    for sha in (first, final):
        state = status(sha, read(sha))
        states.append(state)
        print(f"{sha} {state}")
    if any(s in {"blocked", "unverified"} for s in states):
        return 1
    return 0 if states == ["green", "green"] else 2


def check_current(
    ref: Callable[[], str] = main_ref,
    read_commit: Callable[[str], dict[str, Any]] = commit,
    read_runs: Callable[[str], dict[str, Any]] = fetch,
) -> int:
    final = ref()
    if not re.fullmatch(SHA, final):
        raise ValueError("Invalid main SHA.")
    first = pair_parent(final, read_commit(final))
    if first is None:
        # No additional pair gate. The caller must still use the ordinary main gate.
        result = 3
    else:
        result = check(first, final, read_runs)
    if result in (0, 3) and ref() != final:
        raise ValueError("Main advanced during verification; restart from the new ref.")
    if result == 0:
        print(f"{final} pair-verified")
    elif result == 3:
        print(f"{final} ordinary; existing main gate is still required")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        raise SystemExit(check_current())
    except (ValueError, KeyError, TypeError, subprocess.CalledProcessError, OSError) as error:
        parser.exit(1, f"Pair verification stopped: {error}\n")
