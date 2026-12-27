"""DocOps (https://github.com/icip-cas/DocOps, Apache-2.0): 210 Word, Excel, PowerPoint and PDF
tasks, each checked by its own pytest file against the native files the agent saves.

A task is a folder of the repository's `tasks/`: `instruction.md`, the inputs in `environment/`
and the checks in `tests/`. The benchmark runs both in a container where the inputs sit in
`/root/` and the checks in `/tests/`; here the inputs go into the agent's workspace, and a copy of
the checks has those two paths pointed at the workspace and at the copy. A task passes when every
check passes, as the benchmark's own reward counts it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any

GRADE_TIMEOUT = 600
# Files of a task's environment that build the benchmark's container, not inputs the task names.
_NOT_INPUTS = frozenset({"Dockerfile", "task_metadata.json"})

_BRIEF = (
    "Complete this document task. Its paths under /root/ are in the workspace: /root/x is `x` "
    "there and /root/submission/ is the workspace's `submission` folder.\n\n{instruction}"
)


def docops_tasks(data: Path, wanted: list[str], python: str) -> list[Any]:
    from .external import ExternalTask

    root = data.resolve() / "tasks"
    tasks = []
    for name in wanted:
        folder = root / name
        if not (folder / "instruction.md").is_file():
            raise FileNotFoundError(f"{name}: no task folder in {root}")
        inputs = sorted(
            p
            for p in (folder / "environment").iterdir()
            if p.is_file() and p.name not in _NOT_INPUTS
        )
        tasks.append(
            ExternalTask(
                name=f"docops-{name}",
                brief=_BRIEF.format(
                    instruction=(folder / "instruction.md").read_text(encoding="utf-8")
                ),
                inputs=inputs,
                grade=_grader(folder / "tests", python, renamed_outputs(folder)),
            )
        )
    return tasks


def renamed_outputs(folder: Path) -> list[tuple[str, str]]:
    """(the name the instruction asks for, the name the checks open) for each output whose two
    names differ. In 38 of the tasks, nearly all of level 4, the instruction's "Required Outputs"
    and the checks' metadata name the files differently, so a run that follows the instruction
    would fail on a missing file. The files pair up by extension, in the order both list them."""
    instruction = (folder / "instruction.md").read_text(encoding="utf-8")
    section = instruction.partition("## Required Outputs")[2].partition("\n## ")[0]
    asked = re.findall(r"^\s*- `([^`/]+\.\w+)`", section, re.M)
    meta = json.loads((folder / "tests" / "task_metadata.json").read_text(encoding="utf-8"))
    checked = [Path(p).name for p in (meta.get("output_paths") or {}).values()]
    if not checked and meta.get("output_path"):
        checked = [Path(meta["output_path"]).name]
    pairs = []
    for name in checked:
        same_kind = [a for a in asked if Path(a).suffix == Path(name).suffix]
        if same_kind:
            asked.remove(same_kind[0])
            if same_kind[0] != name:
                pairs.append((same_kind[0], name))
    return pairs


def _grader(
    tests: Path, python: str, renamed: list[tuple[str, str]]
) -> Callable[[Path, Path], dict[str, Any]]:
    def grade(workspace: Path, task_out: Path) -> dict[str, Any]:
        workspace = workspace.resolve()
        submission = workspace / "submission"
        submission.mkdir(exist_ok=True)
        for asked, checked in renamed:
            if (submission / asked).is_file() and not (submission / checked).exists():
                shutil.copy2(submission / asked, submission / checked)
        with tempfile.TemporaryDirectory(prefix="docops-tests-") as scratch:
            copy = Path(scratch) / "tests"
            pointed_copy(tests, copy, workspace)
            report = Path(scratch) / "report.xml"
            env = {**os.environ, "TASK_METADATA_PATH": str(copy / "task_metadata.json")}
            try:
                done = subprocess.run(
                    [python, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                     f"--junitxml={report}", str(copy / "test_outputs.py")],
                    cwd=copy, env=env, capture_output=True, text=True,
                    timeout=GRADE_TIMEOUT, check=False,
                )  # fmt: skip
            except subprocess.TimeoutExpired:
                return {
                    "grader_error": f"no result after {GRADE_TIMEOUT} s",
                    "score_fraction": None,
                }
            if not report.is_file():
                return {
                    "grader_error": (done.stderr or done.stdout)[-3000:],
                    "score_fraction": None,
                }
            score = junit_score(report.read_text(encoding="utf-8"))
            if score.get("grader_error"):
                return score
            if done.returncode != int(bool(score["failed"])):
                return {
                    "grader_error": f"pytest exited with {done.returncode}",
                    "score_fraction": None,
                }
            return score

    return grade


def pointed_copy(tests: Path, copy: Path, workspace: Path) -> None:
    """`tests` copied to `copy`, with the container's `/root/` read as the workspace and
    `/tests/` as the copy, in every check and in the task's metadata."""
    shutil.copytree(tests, copy)
    for path in copy.rglob("*"):
        if path.suffix not in (".py", ".json", ".sh") or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        text = text.replace("/root/", f"{workspace.as_posix()}/").replace(
            "/tests/", f"{copy.as_posix()}/"
        )
        path.write_text(text, encoding="utf-8")


def junit_score(xml: str) -> dict[str, Any]:
    """Pass when every check passed, as the benchmark's reward counts it; the share of checks
    that passed is kept beside it to tell a near miss from nothing done."""
    root = ET.fromstring(xml)
    cases = list(root.iter("testcase"))
    unrun = [
        text
        for case in cases
        for problem in case
        if problem.tag == "error"
        and (text := problem.get("message") or "").startswith("collection failure")
    ]
    if unrun:
        # The checks could not be imported (a missing grader dependency), so nothing was
        # judged: counting it as a fail would lower the mean for the grader's fault.
        return {"grader_error": "; ".join(unrun)[:3000], "score_fraction": None}
    if not cases or any(
        case.find("skipped") is not None or case.find("error") is not None for case in cases
    ):
        return {"grader_error": "incomplete DocOps checks", "score_fraction": None}
    # pytest represents an import inside the test body as a failure, unlike
    # an import at collection. Only inspect the exception class at the start.
    for failure in root.iter("failure"):
        if failure.get("message", "").startswith(("ModuleNotFoundError:", "ImportError:")):
            return {"grader_error": "missing DocOps check dependency", "score_fraction": None}
    failed: list[str] = []
    total = 0
    for case in cases:
        total += 1
        problem = next((c for c in case if c.tag in ("failure", "error")), None)
        if problem is not None:
            message = (problem.get("message") or "").strip().splitlines()
            failed.append(f"{case.get('name')}: {message[0][:300] if message else problem.tag}")
    passed = total - len(failed)
    return {
        "checks": total,
        "checks_passed": passed,
        "failed": failed,
        "check_fraction": passed / total if total else 0.0,
        "score_fraction": 1.0 if total and not failed else 0.0,
    }
