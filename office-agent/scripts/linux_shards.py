"""Split a long Linux run after normal pytest discovery. Only a complete attempt can report."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any

from scripts.ci_scope import DOCS_TESTS

STATIC = Path("src/coscribe/web/static")
OPENXML = "tests/test_openxml_schema.py"
REQUIRED = {OPENXML, "tests/test_slide_sources.py", "tests/test_ratchet.py"}
SHARDS = range(3)


def route(scope: str, tests: list[str]) -> str:
    if scope == "docs" and tests == list(DOCS_TESTS):
        return "docs"
    if scope == "selected" and tests and len(set(tests)) == len(tests):
        return "short" if len(tests) < 200 else "long"
    if scope == "full" and not tests:
        return "long"
    raise ValueError("Inconsistent CI scope and selection")


def require_complete(env: dict[str, str]) -> None:
    """Skipped jobs are green in Actions. The ordinary entry must account for every prerequisite."""
    event = env["GITHUB_EVENT_NAME"]
    if event not in {"pull_request", "push", "schedule"}:
        raise ValueError("The shared prefix caller has its own three trusted jobs")
    long = ["CHECK", "REPORT"]
    if event == "pull_request":
        long.append("DIFF")
    required = {
        ("docs", "docs", "skipped"): ["DOCS"],
        ("selected", "short", "skipped"): ["CHECK", "CHANGED"],
        ("selected", "long", "success"): long,
        ("full", "long", "success"): long,
    }
    key = (env["SCOPE"], env["MODE"], env["SHARDS"])
    if key not in required or any(env[k] != "success" for k in ["CHECKS", *required[key]]):
        raise ValueError(f"Incomplete Linux run {key}. Re-run all jobs.")


def timings(history: Path, counts: Counter[str]) -> dict[str, float]:
    # The existing Windows nightly is a proxy. An absent or broken report cannot change scope.
    modules = {p[:-3].replace("/", "."): p for p in counts}
    seconds: dict[str, float] = defaultdict(float)
    try:
        for report in sorted(history.rglob("windows-junit.xml")):
            for case in ET.parse(report).iter("testcase"):
                name = case.get("classname", "")
                while name and name not in modules:
                    name = name.rpartition(".")[0]
                duration = float(case.get("time", "0"))
                if name and math.isfinite(duration) and duration > 0:
                    seconds[modules[name]] += duration
    except (OSError, ET.ParseError, ValueError):
        seconds.clear()
    unit = median(s / counts[f] for f, s in seconds.items()) if seconds else 1.0
    return {f: seconds.get(f, n * unit) for f, n in counts.items()}


def split(nodes: list[str], history: Path) -> list[list[str]]:
    if len(nodes) != len(set(nodes)):
        raise ValueError("Duplicate pytest node IDs")
    counts = Counter(node.partition("::")[0] for node in nodes)
    weights = timings(history, counts)
    groups: list[list[str]] = [[], [], []]
    totals = [0.0, 0.0, 0.0]
    for path in sorted(counts, key=lambda p: (-weights[p], p)):
        side = min(SHARDS, key=totals.__getitem__)
        groups[side].append(path)
        totals[side] += weights[path]
    if not all(groups) or sorted(sum(groups, [])) != sorted(counts):
        raise ValueError("Expected three nonempty, disjoint partitions")
    return groups


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assets(folder: Path) -> dict[str, str]:
    files = {p.relative_to(folder).as_posix(): digest(p) for p in folder.rglob("*") if p.is_file()}
    if not (folder / "index.html").stat().st_size or not any(f.endswith(".js") for f in files):
        raise ValueError("Missing frontend build")
    return files


def identity() -> list[str]:
    head, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    if head != os.environ["GITHUB_SHA"] or not os.environ["BASE"]:
        raise ValueError("Wrong checkout or missing base")
    return [
        head,
        tree,
        os.environ["BASE"],
        os.environ["GITHUB_RUN_ID"],
        os.environ["GITHUB_RUN_ATTEMPT"],
        os.environ["SCOPE"],
        os.environ["COSCRIBE_TESTS"],
    ]


class Collection:
    def __init__(self) -> None:
        self.nodes: list[str] = []

    def pytest_collectreport(self, report: Any) -> None:
        if report.skipped:
            raise ValueError(f"Skipped collector: {report.nodeid}")

    def pytest_collection_finish(self, session: Any) -> None:
        self.nodes = [item.nodeid for item in session.items]


def check_inventory(plan: dict[str, Any]) -> None:
    nodes, groups = plan["nodes"], plan["groups"]
    files = {node.partition("::")[0] for node in nodes}
    selected = os.environ["COSCRIBE_TESTS"].split()
    if len(nodes) != len(set(nodes)) or not nodes:
        raise ValueError("Missing or duplicate pytest node IDs")
    if len(groups) != len(SHARDS) or not all(groups) or Counter(sum(groups, [])) != Counter(files):
        raise ValueError("Expected three exact, nonempty file partitions")
    if selected:
        if Counter(selected) != Counter(files):
            raise ValueError("Selection and collection differ")
    elif not REQUIRED <= files:
        raise ValueError("Missing mandatory full-suite files")


def make_plan(folder: Path, history: Path) -> None:
    import pytest

    tests = os.environ["COSCRIBE_TESTS"].split()
    collected = Collection()
    code = pytest.main(["--collect-only", "-qq", *tests], plugins=[collected])
    if code:
        raise SystemExit(code)
    groups = split(collected.nodes, history)
    shutil.copytree(STATIC, folder / "static")
    plan = folder / "plan.json"
    manifest = dict(
        identity=identity(), assets=assets(STATIC), nodes=collected.nodes, groups=groups
    )
    check_inventory(manifest)
    plan.write_text(json.dumps(manifest), encoding="utf-8")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"plan={digest(plan)}", file=output)
        for i, files in enumerate(groups):
            print(f"Shard {i}: {len(files)} files")
            if OPENXML in files:
                print(f"openxml={i}", file=output)


def read_json(path: Path) -> dict[str, Any]:
    def distinct(rows: list[tuple[str, Any]]) -> dict[str, Any]:
        if len(rows) != len(dict(rows)):
            raise ValueError(f"Duplicate key in {path.name}")
        return dict(rows)

    return json.loads(path.read_bytes(), object_pairs_hook=distinct)


def read_plan(folder: Path) -> dict[str, Any]:
    path = folder / "plan.json"
    if digest(path) != os.environ["PLAN"]:
        raise ValueError("Wrong plan digest")
    plan = read_json(path)
    if plan["identity"] != identity() or plan["assets"] != assets(folder / "static"):
        raise ValueError("Stale attempt or invalid frontend build. Re-run all jobs.")
    check_inventory(plan)
    return plan


class Outcomes:
    def __init__(self) -> None:
        self.nodes: dict[str, str] = {}
        self.collections: dict[str, list[str]] = {}

    def pytest_xdist_node_collection_finished(self, node: Any, ids: list[str]) -> None:
        worker = node.gateway.id
        if worker in self.collections:
            raise ValueError("Repeated worker collection")
        self.collections[worker] = ids

    def check_workers(self) -> None:
        # Controller reports alone cannot distinguish an incomplete worker collection.
        if set(self.collections) != {f"gw{i}" for i in range(4)} or any(
            ids != self.collections["gw0"] or Counter(ids) != Counter(self.nodes.keys())
            for ids in self.collections.values()
        ):
            raise ValueError("Inconsistent worker discovery")

    def pytest_runtest_logreport(self, report: Any) -> None:
        # xdist sends the controller setup skips as well as calls. A rerun isn't a second test.
        if report.outcome == "rerun":
            self.nodes.pop(report.nodeid, None)
        elif report.when == "call" or (report.when == "setup" and report.skipped):
            if report.nodeid in self.nodes:
                raise ValueError(f"Repeated test: {report.nodeid}")
            self.nodes[report.nodeid] = report.outcome


def validate(plan: dict[str, Any], index: int, nodes: dict[str, str]) -> None:
    files = set(plan["groups"][index])
    expected = {n for n in plan["nodes"] if n.partition("::")[0] in files}
    if not expected or expected != nodes.keys():
        raise ValueError(f"Missing or unexpected tests on shard {index}: {expected ^ nodes.keys()}")
    for node, outcome in nodes.items():
        if outcome == "skipped" and node.partition("::")[0] not in REQUIRED:
            continue
        if outcome != "passed":
            raise ValueError(f"Unexpected {outcome}: {node}")


def run(folder: Path, index: int, result: Path) -> None:
    import pytest

    plan = read_plan(folder)
    files = plan["groups"][index]
    shutil.copytree(folder / "static", STATIC)
    if OPENXML in files and not (
        shutil.which("dotnet") and Path(os.environ["COSCRIBE_OPENXML_CHECK"]).is_file()
    ):
        raise ValueError("Missing Open XML SDK validator")
    outcomes = Outcomes()
    flags = ["-q", "-n", "4", "--reruns", "1", "--cov", "--cov-report=", "--cov-fail-under=0"]
    code = pytest.main([*flags, *files], plugins=[outcomes])
    if code:
        raise SystemExit(code)
    outcomes.check_workers()
    validate(plan, index, outcomes.nodes)
    result.mkdir()
    data = Path(".coverage").rename(result / "coverage.data")
    receipt = dict(
        plan=os.environ["PLAN"], shard=index, nodes=outcomes.nodes, coverage=digest(data)
    )
    (result / "result.json").write_text(json.dumps(receipt), encoding="utf-8")


def combine(root: Path) -> None:
    from coverage import CoverageData

    prefix = "linux-" + os.environ["GITHUB_RUN_ATTEMPT"] + "-"
    if {p.name for p in root.iterdir()} != {prefix + s for s in ("plan", "0", "1", "2")}:
        raise ValueError("Expected this attempt's plan and three shards. Re-run all jobs.")
    plan = read_plan(root / (prefix + "plan"))
    combined = CoverageData()
    combined.erase()
    all_nodes: list[str] = []
    inventory = None
    for i in SHARDS:
        folder = root / (prefix + str(i))
        data = folder / "coverage.data"
        result = read_json(folder / "result.json")
        if type(result["shard"]) is not int or (
            result["plan"],
            result["shard"],
            result["coverage"],
        ) != (
            os.environ["PLAN"],
            i,
            digest(data),
        ):
            raise ValueError(f"Invalid receipt on shard {i}")
        validate(plan, i, result["nodes"])
        all_nodes.extend(result["nodes"])
        # coverage combine can warn and continue after an unreadable input. Require each one.
        raw = CoverageData(basename=str(data))
        raw.read()
        sources = raw.measured_files()
        if not raw.has_arcs() or not any(raw.arcs(p) for p in sources):
            raise ValueError(f"No branch data on shard {i}")
        if inventory is None:
            inventory = sources
        if inventory != sources or raw.measured_contexts() != {""}:
            raise ValueError("Different measured files or coverage contexts")
        source = Path("src/coscribe").resolve()
        if any(
            not Path(p).is_file() or not Path(p).resolve().is_relative_to(source) for p in sources
        ):
            raise ValueError(f"Unexpected coverage paths on shard {i}")
        combined.update(raw)
    if sorted(all_nodes) != sorted(plan["nodes"]):
        raise ValueError("The shard union does not match the original collection")
    combined.write()
    print(f"{len(all_nodes)} test outcomes verified across three shards")


if __name__ == "__main__":
    if os.environ["GITHUB_EVENT_NAME"] not in {"pull_request", "push", "schedule"}:
        raise ValueError("The prefix must keep its trusted serial command")
    if sys.argv[1:] == ["gate"]:
        require_complete(dict(os.environ))
        raise SystemExit(0)
    mode = route(os.environ["SCOPE"], os.environ["COSCRIBE_TESTS"].split())
    temp = Path(os.environ["RUNNER_TEMP"])
    if sys.argv[1] == "route":
        print(f"mode={mode}")
    elif mode != "long":
        raise ValueError("Cannot shard a short run")
    elif sys.argv[1] == "plan":
        make_plan(temp / "input", temp / "history")
    elif sys.argv[1] == "run":
        run(temp / "input", int(sys.argv[2]), temp / "result")
    elif sys.argv[1] == "combine":
        combine(temp / "inputs")
    else:
        raise ValueError("Unknown command")
