"""Print the browser specs that run before a merge, one path per line.

    python scripts/e2e_specs.py

`frontend/tests/e2e/specs.json` is the one list: `run`, and `left_out` with a reason each. Exit 1
when a spec file is in neither, so a new one is never skipped unnoticed, or when the list and the
files disagree in another way.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SPECS = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "e2e"
SUFFIX = ".spec.ts"


def selected(folder: Path) -> list[str]:
    """The names to run. ValueError says everything wrong with the list."""
    listed = json.loads((folder / "specs.json").read_text(encoding="utf-8"))
    run, left_out = listed["run"], listed["left_out"]
    files = {path.name.removesuffix(SUFFIX) for path in folder.glob(f"*{SUFFIX}")}
    problems = [f"{n}{SUFFIX} is in neither list" for n in files - set(run) - set(left_out)]
    problems += [f"{n}{SUFFIX} does not exist" for n in {*run, *left_out} - files]
    problems += [f"{n}{SUFFIX} is listed twice" for n in {n for n in run if run.count(n) > 1}]
    problems += [f"{n}{SUFFIX} is in both lists" for n in set(run) & set(left_out)]
    problems += [
        f"{n}{SUFFIX} is left out without a reason"
        for n, why in left_out.items()
        if not str(why).strip()
    ]
    if not run:
        problems.append("no spec runs")
    if problems:
        raise ValueError("\n".join(sorted(problems)))
    return list(run)


def main() -> int:
    try:
        names = selected(SPECS)
    except ValueError as exc:
        for line in str(exc).splitlines():
            print(f"::error::tests/e2e/specs.json: {line}", file=sys.stderr)
        return 1
    for name in names:
        print(f"tests/e2e/{name}{SUFFIX}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
