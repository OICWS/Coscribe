"""Check that the tests a pull request would select include every test its change can break.

For each module picked, every function and method in it is made to raise on its first line,
the whole suite runs, and each test that fails is looked up in what `ci_scope.py` selects for a
change to that module. A failing test that was not selected is a dependency the import graph
missed (decision 0059): the run fails and names it.

    python scripts/selection_audit.py --pick 3 --seed 2026-11-23    # what the nightly run does
    python scripts/selection_audit.py src/coscribe/tools/office/pdf/__init__.py

The module is restored afterwards, also when the run is stopped.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import math
import random
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import suppress
from pathlib import Path
from time import monotonic
from typing import Any

import pytest
from _pytest.junitxml import bin_xml_escape, mangle_test_address

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ci_scope", ROOT / "scripts" / "ci_scope.py")
assert _spec is not None and _spec.loader is not None
ci_scope = importlib.util.module_from_spec(_spec)
sys.modules["ci_scope"] = ci_scope
_spec.loader.exec_module(ci_scope)

MARK = "selection audit"
# Vendored code is left alone (scripts/ratchet.py), and a module this small has nothing to break.
SKIPPED = ("/_native_",)
MIN_FUNCTIONS = 3


class _Raise(ast.NodeTransformer):
    def __init__(self) -> None:
        self.count = 0

    def _visit(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.AST:
        self.generic_visit(node)
        raise_ = ast.parse(f"raise RuntimeError({MARK!r})").body[0]
        body = node.body
        # A docstring stays first, so `__doc__` (the tool schemas read it) is unchanged.
        keep = (
            1
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            else 0
        )
        node.body = [*body[:keep], raise_, *body[keep:]]
        self.count += 1
        return node

    visit_FunctionDef = _visit
    visit_AsyncFunctionDef = _visit


def broken(source: str) -> tuple[str, int]:
    tree = ast.parse(source)
    transformer = _Raise()
    tree = transformer.visit(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), transformer.count


def candidates() -> list[str]:
    found = []
    app = (ROOT / "src" / "coscribe").rglob("*.py")
    for path in sorted([*app, *ci_scope.workspace_sources(ROOT)]):
        rel = path.relative_to(ROOT).as_posix()
        if any(s in rel for s in SKIPPED):
            continue
        if broken(path.read_text(encoding="utf-8"))[1] >= MIN_FUNCTIONS:
            found.append(rel)
    return found


def imports_cleanly(rel: str) -> bool:
    module = ci_scope.module_of(ci_scope.PREFIX + rel)
    if module is None:
        return False
    # The adapter is a workspace member but is not installed with the app.
    cwd = ROOT / rel.partition("/src/")[0] / "src" if rel.startswith("packages/") else ROOT
    result = subprocess.run(
        [sys.executable, "-c", f"import importlib; importlib.import_module({module!r})"],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


class IncompleteAudit(Exception):
    """No reliable comparison can be made for this round."""


# Compare a multiset, including repeated items, without writing individual IDs.
_Row = tuple[str, str, tuple[str, ...], str]


def _digest(rows: list[_Row]) -> str:
    return hashlib.sha256(json.dumps(sorted(rows)).encode("ascii")).hexdigest()


def _row(nodeid: str, *tags: str) -> _Row:
    # Use the same address and escaping as pytest's JUnit reporter.
    *classes, name = mangle_test_address(nodeid)
    file = nodeid.partition("::")[0] if {"failure", "error"}.intersection(tags) else ""
    return ".".join(classes), bin_xml_escape(name), tuple(sorted(tags)), file


_PROGRESS_SECONDS = 120
_PHASES = ("ready", "collected", "setup", "call", "teardown", "down", "lost")


def _progress(junit: Path) -> str:
    # Only fixed labels, counts and elapsed times leave the temporary directory.
    try:
        count, stage, snapshot, workers = json.loads(
            junit.with_suffix(".progress").read_text(encoding="ascii")
        )
        if type(count) is not int or stage not in (
            "reports",
            "expected-count-reached",
            "sessionfinish-entered",
        ):
            return "progress unavailable"
        if not isinstance(workers, list) or len(workers) > 8:
            return "progress unavailable"
        if type(snapshot) not in (int, float) or not math.isfinite(snapshot):
            return "progress unavailable"
        parts = [f"finished={count} stage={stage} snapshot_age={monotonic() - snapshot:.0f}s"]
        for index, worker in enumerate(workers):
            if not isinstance(worker, list) or len(worker) != 2:
                return "progress unavailable"
            phase, seen = worker
            if (
                phase not in _PHASES
                or type(seen) not in (int, float)
                or not math.isfinite(seen)
                or seen > snapshot
            ):
                return "progress unavailable"
            parts.append(f"w{index}_last={phase} age_at_snapshot={snapshot - seen:.0f}s")
        return " ".join(parts)
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return "progress unavailable"


class _Completion:
    """Observe the controller only. Every executed item reports teardown, even a setup skip."""

    def __init__(self, junit: Path) -> None:
        self.junit = junit
        self.finished = 0
        self.collection_errors = 0
        self.inventory: Counter[str] | None = None
        self.completed: Counter[str] = Counter()
        self.rows: list[_Row] = []
        self.pending: dict[tuple[str, str], str | None] = {}
        self.split = 0
        self.teardown_errors = 0
        self.expected: int | None = None
        self.next_snapshot = 0.0
        self.milestones: set[tuple[str, str]] = set()
        self.activity: dict[str, tuple[str, float]] = {}

    def _observe(self, worker: str = "", phase: str = "") -> None:
        # Controller arrival, not worker execution time. Stable anonymous slots in arrival order.
        now = monotonic()
        milestone = None
        if phase in _PHASES and (worker in self.activity or len(self.activity) < 8):
            self.activity[worker] = (phase, now)
            if phase in ("ready", "collected", "down", "lost"):
                milestone = (worker, phase)
        stage = "reports"
        if self.finished == self.expected:
            stage = "expected-count-reached"
        if not phase:
            stage = "sessionfinish-entered"
        if stage != "reports":
            milestone = ("", stage) if milestone is None else milestone
        # No timer thread. Silence leaves a dated snapshot, never a live count.
        if milestone is not None and milestone not in self.milestones:
            self.milestones.add(milestone)
        elif now < self.next_snapshot:
            return
        self.next_snapshot = now + _PROGRESS_SECONDS
        with suppress(OSError):
            tmp = self.junit.with_suffix(".next")
            data = [self.finished, stage, now, list(self.activity.values())]
            tmp.write_text(json.dumps(data), encoding="ascii")
            tmp.replace(self.junit.with_suffix(".progress"))

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodeready(self, node: Any) -> None:
        self._observe(node.gateway.id, "ready")

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node: Any, error: object) -> None:
        self._observe(node.gateway.id, "lost" if error is not None else "down")

    @pytest.hookimpl(optionalhook=True)
    def pytest_xdist_node_collection_finished(self, node: Any, ids: list[str]) -> None:
        # Each worker reports the full inventory. xdist checks agreement and order.
        if self.inventory is None:
            self.inventory = Counter(ids)
            self.expected = len(ids)
        self._observe(node.gateway.id, "collected")

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        # A failed collector can leave every worker with the same partial inventory.
        if report.failed:
            self.collection_errors += 1
        elif report.skipped:
            self.rows.append(_row(report.nodeid, "skipped"))

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        key = (getattr(report, "worker_id", ""), report.nodeid)
        if report.when in ("setup", "call"):
            self._observe(key[0], report.when)
        tag = "skipped" if report.skipped else ""
        if report.failed:
            tag = "failure" if report.when == "call" else "error"
        if report.when == "setup":
            self.pending[key] = tag or None  # A passed setup still needs a call.
            return
        if report.when == "call":
            if key in self.pending:
                self.pending[key] = tag
            return
        if report.when != "teardown":
            return
        outcome = self.pending.pop(key, None)
        if outcome is None:
            self._observe(key[0], "teardown")
            return  # Missing setup or call. Inventory reconciliation will fail.
        self.completed[report.nodeid] += 1
        self.teardown_errors += int(report.failed)
        if outcome == "failure" and report.failed:
            self.split += 1
            self.rows.append(_row(report.nodeid, outcome))
            outcome = ""
        self.rows.append(_row(report.nodeid, *(t for t in (outcome, tag) if t)))
        self.finished += 1
        self._observe(key[0], "teardown")

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        self._observe()
        if self.inventory is None:
            self.inventory = Counter(item.nodeid for item in session.items)
        if not self.pending and self.completed == self.inventory:
            self.junit.with_suffix(".digest").write_text(_digest(self.rows), encoding="ascii")
        self.junit.with_suffix(".counts").write_text(
            f"{session.testscollected} {self.finished} "
            f"{session.testsfailed} {self.collection_errors} "
            f"{self.split} {self.teardown_errors}",
            encoding="ascii",
        )


def pytest_sessionstart(session: pytest.Session) -> None:
    config = session.config
    if not hasattr(config, "workerinput"):
        config.pluginmanager.register(_Completion(Path(config.getoption("--junitxml"))))


def _validate(junit: Path, root: ET.Element, status: int) -> None:
    collected, finished, failed, collection_errors, split, teardown_errors = map(
        int, junit.with_suffix(".counts").read_text(encoding="ascii").split()
    )
    if collection_errors:
        raise IncompleteAudit("collection failed")
    if collected <= 0 or collected != finished:
        raise IncompleteAudit(f"collected={collected} finished={finished}")
    if root.tag != "testsuites":
        raise IncompleteAudit("unexpected JUnit root")
    (suite,) = root.findall("testsuite")
    cases = suite.findall("testcase")
    # A failed call followed by a teardown error has two rows for one item.
    # pytest 9.2 counts rows. 9.0.3 counts that pair once, but counts a passing
    # call and its teardown error twice even though they share a row.
    items = len(cases) - split
    legacy_total = items + teardown_errors - split
    if items < collected or not 0 <= split <= teardown_errors <= int(suite.attrib["errors"]):
        raise IncompleteAudit("inconsistent JUnit test count")
    if int(suite.attrib["tests"]) not in (len(cases), legacy_total):
        raise IncompleteAudit("inconsistent JUnit test count")
    for tag, key in (("failure", "failures"), ("error", "errors"), ("skipped", "skipped")):
        if len(suite.findall(f"testcase/{tag}")) != int(suite.attrib[key]):
            raise IncompleteAudit("inconsistent JUnit outcomes")
    if failed != int(suite.attrib["failures"]) + int(suite.attrib["errors"]) or (
        bool(failed) != (status == pytest.ExitCode.TESTS_FAILED)
    ):
        raise IncompleteAudit("pytest and JUnit disagree")


def failing_tests(junit: Path, status: int | None = None) -> set[str]:
    root = ET.parse(junit).getroot()
    if status is not None:
        _validate(junit, root, status)
    failed = set()
    rows = []
    for case in root.iter("testcase"):
        tags = tuple(sorted(c.tag for c in case if c.tag in ("failure", "error", "skipped")))
        classname = case.get("classname", "")
        file = ""
        if "failure" in tags or "error" in tags:
            parts = classname.split(".")
            for i in range(len(parts), 0, -1):
                file = "/".join(parts[:i]) + ".py"
                if (ROOT / file).is_file():
                    failed.add(file)
                    break
            else:
                raise IncompleteAudit("unmapped JUnit failure")
        rows.append((classname, case.get("name", ""), tags, file))
    if status is not None and junit.with_suffix(".digest").read_text(encoding="ascii") != _digest(
        rows
    ):
        raise IncompleteAudit("JUnit identity or outcome mismatch")
    return failed


def _run_suite(junit: Path, pytest_args: list[str]) -> set[str]:
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "scripts.selection_audit",
        f"--junitxml={junit}",
        *pytest_args,
    ]
    start = monotonic()
    print("   pytest started", flush=True)
    with subprocess.Popen(
        command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as process:
        while True:
            try:
                status = process.wait(timeout=_PROGRESS_SECONDS)
                break
            except subprocess.TimeoutExpired:
                print(f"   pytest {monotonic() - start:.1f}s {_progress(junit)}", flush=True)
    print(f"   pytest {monotonic() - start:.1f}s exit={status}", flush=True)
    if status not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED):
        raise IncompleteAudit("abnormal pytest exit")
    try:
        return failing_tests(junit, status)
    except (OSError, ET.ParseError, KeyError, ValueError) as exc:
        raise IncompleteAudit("missing or invalid completion evidence") from exc


def audit(rel: str, pytest_args: list[str]) -> list[str]:
    """The failing test files a change to `rel` would not have run."""
    path = ROOT / rel
    original = path.read_text(encoding="utf-8")
    scope, tests = ci_scope.plan([ci_scope.PREFIX + rel])
    selected = set(tests)
    text, count = broken(original)
    print(f"== {rel}: {count} functions raise; scope={scope}; {len(selected)} files", flush=True)
    try:
        path.write_text(text, encoding="utf-8")
        if not imports_cleanly(rel):
            print("   skipped: the module runs its own functions on import", flush=True)
            return []
        with tempfile.TemporaryDirectory() as tmp:
            failed = _run_suite(Path(tmp) / "junit.xml", pytest_args)
    finally:
        path.write_text(original, encoding="utf-8")
    missed = sorted(failed - selected)
    print(f"   {len(failed)} test files failed; not selected: {missed or 'none'}", flush=True)
    return missed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("modules", nargs="*", help="paths under office-agent/")
    parser.add_argument("--pick", type=int, default=0, help="also pick this many at random")
    parser.add_argument("--seed", default="", help="the random pick's seed (the date, nightly)")
    parser.add_argument("--pytest-args", default="-n 4", help="passed on to pytest")
    args = parser.parse_args(argv)
    modules = list(args.modules)
    if args.pick:
        pool = [m for m in candidates() if m not in modules]
        modules += random.Random(args.seed).sample(pool, min(args.pick, len(pool)))
    misses = {}
    incomplete = False
    for index, module in enumerate(modules, 1):
        start = monotonic()
        print(f"Round {index}/{len(modules)} started", flush=True)
        try:
            misses[module] = audit(module, args.pytest_args.split())
        except IncompleteAudit as exc:
            print(f"::error::Round {index} incomplete: {exc}", flush=True)
            incomplete = True
        print(f"Round {index} elapsed {monotonic() - start:.1f}s", flush=True)
    misses = {m: t for m, t in misses.items() if t}
    for module, tests in misses.items():
        print(f"::error::A change to {module} breaks {', '.join(tests)}, which it does not select.")
    return 1 if misses or incomplete else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
