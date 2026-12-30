"""Prepare a read-only Linux prefix on trusted main. Checkout receipts confer no merge authority."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

# -I excludes both the caller's PYTHONPATH and this directory.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import ci_scope, merge_candidate

REPO = "OICWS/Coscribe"
CALLER = f"{REPO}/.github/workflows/merge-candidate.yml@refs/heads/main"
WORKFLOW = ".github/workflows/office-agent-ci.yml"
# The tree pins every tracked byte. Name the inputs an independent reader needs
# to inspect directly, including the manifest of expected fidelity file digests.
INPUTS = (
    WORKFLOW,
    ".github/workflows/merge-candidate.yml",
    ".github/actions/openxml-check/action.yml",
    "office-agent/scripts/check.sh",
    "office-agent/pyproject.toml",
    "office-agent/uv.lock",
    "office-agent/frontend/package-lock.json",
    "office-agent-desktop/package-lock.json",
    "office-agent/scripts/openxml_check/packages.lock.json",
    "office-agent/evals/fidelity/tasks.toml",
)
LANES = {
    "test": (
        "Decide what to check",
        "Install frontend dependencies",
        "Install coscribe",
        "Build Microsoft's schema check",
        "Checks",
    ),
    "desktop": ("Run npm ci", "Run npm run typecheck", "Run npm run test:browser"),
    "pdf-without-langgraph": ("Run the fixed PDF job without a graph executor",),
}
SHA = re.compile("[0-9a-f]{40}")
NUMBER = re.compile("[1-9][0-9]*")
git = merge_candidate.git


def require(ok: object, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def encode(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def ordered(heads: str) -> list[str]:
    entries = heads.split(" ")
    require(all(re.fullmatch("[1-9][0-9]*:[0-9a-f]{40}", e) for e in entries), "heads")
    numbers = [e.split(":")[0] for e in entries]
    require(len(set(numbers)) == len(numbers), "duplicate PR")
    return numbers


# The tests directory mixes product checks and rules for the build itself.
# A new path, a deleted check or a control change needs the ordinary review route.
CONTROL_TEST = re.compile(
    r"(?:^|_)(?:ci|pr|e2e|merge|queue|candidate|train|prefix|gates?|controls?|policy|"
    r"flaky|mutations?|shards?|sharding|release|locked|installs?|ratchet|audit|governance|"
    r"review|loosened|weekly|freshness|licenses|linux|windows|evals?|screenshots|"
    r"boundary|budgets?|concurrency|footer|measurements|lock|build|config|timeout|retry)(?:_|$)"
)


def product_test(name: str) -> bool:
    return bool(
        re.fullmatch(r"office-agent/tests/(?:web/|tools/office/pptx/)?test_[a-z0-9_]+\.py", name)
        and name.removeprefix("office-agent/") not in ci_scope.ALWAYS
        and not CONTROL_TEST.search(Path(name).stem)
        and Path(name).stem
        not in {
            "test_openxml_schema",
            "test_slide_sources",
            "test_pdf_job",
            "test_check_office",
            "test_office_open_check",
            "test_model_catalog",
            "test_tool_titles",
            "test_tool_schema_snapshot",
            "test_wire_ts",
        }
    )


def check_changes(parent: str, tree: str) -> None:
    # Limit the dormant entry to ordinary code prefixes. In particular, a later PR
    # cannot undo an earlier change to a workflow and make the batch look safe.
    changes = subprocess.check_output(
        ["git", "diff", "--raw", "-z", "--no-renames", parent, tree, "--"]
    ).split(b"\0")
    require(changes[-1] == b"" and len(changes) > 1, "empty or unreadable prefix")
    for meta, path in zip(changes[:-1:2], changes[1::2], strict=True):
        old, new = meta[1:].split()[:2]
        require({old, new} <= {b"000000", b"100644", b"100755"}, "link or submodule")
        name = path.decode()
        parts = Path(name)
        require(
            not any(p.startswith(".") for p in parts.parts)
            and parts.name
            not in {
                "pyproject.toml",
                "pytest.ini",
                "ruff.toml",
                "mypy.ini",
                "package.json",
                "package-lock.json",
                "uv.lock",
                "tsconfig.json",
                "setup.cfg",
                "tox.ini",
            },
            "unsupported configuration",
        )
        require(
            name.startswith(
                (
                    "office-agent/src/",
                    "office-agent/frontend/src/",
                    "office-agent-desktop/src/",
                )
            )
            or re.fullmatch(r"docs/log/[^/]+\.md", name)
            or re.fullmatch(r"office-agent/packages/[^/]+/src/.+", name)
            or (old == new == b"100644" and product_test(name)),
            f"unsupported prefix path: {name!r}",
        )


def plans(base: str, heads: str, run: str) -> tuple[str, list[str]]:
    """Build on already fetched, reviewed heads. The trusted planner retains these exact bytes."""
    numbers = ordered(heads)
    require(SHA.fullmatch(base) and NUMBER.fullmatch(run), "base or run")
    inputs = {}
    for entry in git("ls-tree", "--full-tree", base, "--", *INPUTS).splitlines():
        mode, kind, oid, path = entry.split()
        require(mode in {"100644", "100755"} and kind == "blob", "unexpected CI input")
        inputs[path] = oid
    require(inputs.keys() == set(INPUTS), "missing CI input")
    tip = merge_candidate.candidate(base, heads)
    chain = git("log", "--first-parent", "--reverse", "--format=%H %P %T", f"{base}..{tip}")
    trees = [git("rev-parse", base + "^{tree}")]
    parent = base
    result = []
    for i, (number, row) in enumerate(zip(numbers, chain.splitlines(), strict=True), 1):
        commit, previous, tree = row.split()
        require(previous == parent, "unexpected parent")
        check_changes(trees[-1], tree)
        trees.append(tree)
        parent = commit
        result.append(
            encode(
                dict(
                    base=base,
                    trees=trees,
                    inputs=inputs,
                    run=run,
                    attempt="1",
                    through=number,
                    heads=" ".join(heads.split()[:i]),
                    caller=CALLER,
                    workflow=WORKFLOW,
                )
            )
        )
    require(parent == tip, "wrong tip")
    return tip, result


def receipt(plan: str, lane: str, check: int) -> bytes:
    require(lane in LANES and type(check) is int and check > 0, "lane or check")
    return encode(dict(plan=json.loads(plan), lane=lane, check=check)).encode()


def check_live(base: str, heads: str) -> None:
    refs = {"refs/heads/main": base}
    for entry in heads.split():
        number, sha = entry.split(":")
        refs[f"refs/pull/{number}/head"] = sha
    live = git(
        "-c",
        "credential.helper=!gh auth git-credential",
        "ls-remote",
        "--exit-code",
        "--refs",
        "origin",
        *refs,
    )
    require(
        sorted(live.splitlines()) == sorted(f"{sha}\t{ref}" for ref, sha in refs.items()),
        "main or PR head moved",
    )


def prepare() -> None:
    """Run before checkout of any candidate code. Only the main dispatcher may opt in."""
    env = os.environ
    base, run = env["GITHUB_SHA"], env["GITHUB_RUN_ID"]
    job = json.loads(env["PREFIX_JOB"])
    require(
        env["GITHUB_REPOSITORY"] == REPO
        and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
        and env["GITHUB_REF"] == "refs/heads/main"
        and env["GITHUB_WORKFLOW_REF"] == CALLER
        and env["GITHUB_WORKFLOW_SHA"] == base
        and env["GITHUB_RUN_ATTEMPT"] == "1"
        and job["workflow_sha"] == base
        and job["workflow_file_path"] == WORKFLOW
        and job["workflow_repository"] == REPO,
        "untrusted workflow or attempt",
    )
    inputs = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_bytes())["inputs"]
    heads = env["PREFIX_HEADS"]
    numbers = ordered(heads)
    pulls = inputs["pulls"].split()
    require(
        inputs.get("full_prefix") == "true"
        and inputs["separately"] == "true"
        and all(NUMBER.fullmatch(p) for p in pulls)
        and len(set(pulls)) == len(pulls)
        and pulls[: len(numbers)] == numbers
        and numbers[-1] == env["PREFIX_THROUGH"],
        "dispatch order or opt-in",
    )
    require(git("rev-parse", "HEAD") == base and not git("status", "--porcelain"), "checkout")
    merge_candidate.fetch_heads(heads)
    tip, expected = plans(base, heads, run)
    require(env["PREFIX_PLAN"] == expected[-1], "plan mismatch")
    check_live(base, heads)
    raw = receipt(expected[-1], env["GITHUB_JOB"], job["check_run_id"])
    with (Path(env["RUNNER_TEMP"]) / "prefix.json").open("xb") as out:
        out.write(raw)
    tree = git("rev-parse", tip + "^{tree}")
    Path(env["GITHUB_OUTPUT"]).write_text(f"commit={tip}\ntree={tree}\n", encoding="utf-8")


def verify_batch(
    base: str,
    heads: str,
    expected_run_id: int,
    run: dict[str, Any],
    evidence: list[tuple[dict[str, Any], dict[str, Any], bytes]],
) -> None:
    """After the run, check all three lanes per prefix against independently pinned inputs.

    A future reader must supply authenticated Actions job and artifact records and
    original ZIP bytes. No matrix output or self-reported green flag is authoritative.
    """
    require(
        run["repository"]["full_name"] == REPO
        and run["head_sha"] == base
        and run["head_branch"] == "main"
        and run["event"] == "workflow_dispatch"
        and run["status"] == "completed"
        and run["conclusion"] == "success"
        and type(run["id"]) is int
        and run["id"] == expected_run_id
        and run["id"] > 0
        and type(run["run_attempt"]) is int
        and run["run_attempt"] == 1
        and run["path"] == ".github/workflows/merge-candidate.yml",
        "wrong candidate run",
    )
    # Recompute every prefix, so a green last job cannot hide a missing predecessor.
    _, expected = plans(base, heads, str(run["id"]))
    want = {}
    for plan in expected:
        row = json.loads(plan)
        for lane in LANES:
            key = f"prefix-{row['run']}-1-{row['through']}-{lane}"
            want[key] = (plan, lane)
    require(len(want) == len(expected) * len(LANES), "duplicate prefix")
    seen: set[int] = set()
    checks: set[int] = set()
    for job, artifact, blob in evidence:
        name = artifact["name"]
        require(name in want, "extra or duplicate receipt")
        plan, lane = want.pop(name)
        row = json.loads(plan)
        check = int(job["check_run_url"].rsplit("/", 1)[-1])
        steps = job["steps"]
        required = (
            "Require the main candidate caller",
            "Verify cumulative trees on trusted main",
            "Check out the verified prefix",
            "Save the prefix checkout identity",
            *LANES[lane],
        )
        require(
            [(s["name"], s["conclusion"]) for s in steps if s["name"] in required]
            == [(name, "success") for name in required]
            and all(s["conclusion"] in {"success", "skipped"} for s in steps)
            and job["run_id"] == run["id"]
            and type(job["run_attempt"]) is int
            and job["run_attempt"] == 1
            and job["head_sha"] == row["base"]
            and job["status"] == "completed"
            and job["conclusion"] == "success"
            and job["check_run_url"] == f"https://api.github.com/repos/{REPO}/check-runs/{check}"
            and check not in checks,
            "wrong or failed job",
        )
        require(
            artifact["workflow_run"]["id"] == run["id"]
            and artifact["workflow_run"]["head_sha"] == row["base"]
            and artifact["expired"] is False
            and type(artifact["id"]) is int
            and artifact["id"] > 0
            and artifact["id"] not in seen
            and artifact["digest"] == "sha256:" + hashlib.sha256(blob).hexdigest(),
            "untrusted artifact",
        )
        checks.add(check)
        seen.add(artifact["id"])
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            raw = receipt(plan, lane, check)
            require(
                archive.namelist() == ["prefix.json"]
                and archive.getinfo("prefix.json").file_size == len(raw)
                and archive.read("prefix.json") == raw,
                "wrong checkout receipt",
            )
    require(not want, "incomplete prefix or predecessor")
    check_live(base, heads)


if __name__ == "__main__":
    prepare()
