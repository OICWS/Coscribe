"""Split long revision checks across Windows runners by individual test time.

Small xdist batches start the same module's isolated scripts concurrently on one machine.
Keep normal worker scheduling and split this module across the two machines instead.
"""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from scripts import ci_scope

REVISIONS = "tests/test_office_revision_checks.py"


def revision_cases(history: Path) -> list[str]:
    """Names assigned to the first runner, using the last nightly's per-case durations."""
    module = REVISIONS[:-3].replace("/", ".")
    times = {
        case.attrib["name"]: float(case.get("time", "0"))
        for report in history.rglob("windows-junit.xml")
        for case in ET.parse(report).iter("testcase")
        if case.get("classname") == module
    }
    totals = [0.0, 0.0]
    first = []
    for name in sorted(times, key=lambda n: (-times[n], n)):
        side = 0 if totals[0] <= totals[1] else 1
        if side == 0:
            first.append(name)
        totals[side] += max(times[name], 0.001)
    return first if all(totals) else []


def split(tests: list[str], history: Path) -> tuple[list[str], list[str]]:
    original = ci_scope.windows_shards(tests, history)
    # In full mode the two complementary ignore lists together name the discovered files.
    files = tests or [arg.removeprefix("--ignore=") for shard in original for arg in shard]
    if REVISIONS not in files or len(files) < 3 or not (first := revision_cases(history)):
        return original
    # Balance the rest independently. Even stale timings must leave both runners work.
    left, right = ci_scope.windows_shards([p for p in files if p != REVISIONS], history)
    if tests:
        left.append(REVISIONS)
        right.append(REVISIONS)
    else:
        left, right = [f"--ignore={p}" for p in right], [f"--ignore={p}" for p in left]
    for index, shard in enumerate((left, right)):
        shard.extend(
            ["-p", "scripts.windows_shards", "--revision-shard", json.dumps([index, first])]
        )
    return left, right


def pytest_addoption(parser: Any) -> None:
    parser.addoption("--revision-shard", required=True)


def pytest_collection_modifyitems(config: Any, items: list[Any]) -> None:
    side, first = json.loads(config.getoption("--revision-shard"))
    # Compare with the live collection, so renamed and new tests go to the second runner.
    revisions, others, omitted = [], [], []
    for item in items:
        if not item.nodeid.startswith(REVISIONS + "::"):
            others.append(item)
        elif (item.name in first) == (side == 0):
            revisions.append(item)
        else:
            omitted.append(item)
    if omitted:
        config.hook.pytest_deselected(items=omitted)
    # Give the slow group to a worker at startup instead of near the end of the queue.
    items[:] = revisions + others


if __name__ == "__main__":
    kind, selected = ci_scope.plan(sys.stdin.read().splitlines())
    print(f"scope={kind}")
    if kind != "docs":
        for number, args in enumerate(split(selected, Path(sys.argv[1])), start=1):
            print(f"shard{number}={json.dumps(args)}")
