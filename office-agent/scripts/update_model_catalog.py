"""Refresh the bundled model catalog from models.dev and say what changed (decision 0055).

    python office-agent/scripts/update_model_catalog.py [--summary FILE] [--pr-body FILE]

Writes `src/coscribe/runtime/models/catalog.json` from https://models.dev/api.json and prints the
models added and removed and the capabilities that changed; `--summary` also writes that as
Markdown. `--pr-body` writes the complete pull request description. Exits 0 either way.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

# Loaded by path, not through `coscribe.runtime`, so the scheduled job needs no dependencies.
_spec = importlib.util.spec_from_file_location(
    "catalog",
    Path(__file__).resolve().parents[1] / "src" / "coscribe" / "runtime" / "models" / "catalog.py",
)
assert _spec is not None and _spec.loader is not None
_catalog = importlib.util.module_from_spec(_spec)
sys.modules["catalog"] = _catalog
_spec.loader.exec_module(_catalog)
CATALOG_PATH, SOURCE_URL, dumps, trim = (
    _catalog.CATALOG_PATH,
    _catalog.SOURCE_URL,
    _catalog.dumps,
    _catalog.trim,
)

_LISTED = 40


def fetch() -> dict[str, Any]:
    request = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "coscribe-catalog"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data: dict[str, Any] = json.load(response)
    return data


def changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Markdown lines: the models added, removed and changed between two catalogs."""
    before, after = old.get("models", {}), new["models"]
    added = sorted(after.keys() - before.keys())
    removed = sorted(before.keys() - after.keys())
    changed = []
    for key in sorted(after.keys() & before.keys()):
        diff = [
            f"{field} {before[key].get(field)!r} -> {after[key].get(field)!r}"
            for field in sorted(before[key].keys() | after[key].keys())
            if field != "name" and before[key].get(field) != after[key].get(field)
        ]
        if diff:
            changed.append(f"`{key}`: " + "; ".join(diff))
    lines: list[str] = []
    for title, rows in (("Added", added), ("Removed", removed), ("Changed", changed)):
        if not rows:
            continue
        lines.append(f"### {title} ({len(rows)})")
        lines += [f"- {r}" if r.startswith("`") else f"- `{r}`" for r in rows[:_LISTED]]
        if len(rows) > _LISTED:
            lines.append(f"- and {len(rows) - _LISTED} more")
    return lines


def pr_body(summary: str) -> str:
    """The scheduled job uses the same description for a new PR and an existing one."""
    return f"""## What and why

Refresh the bundled catalog so Coscribe can look up current models and capabilities offline.

## Issue

none: the routine catalog refresh under decision 0055.

## Area

runtime
Touches: `office-agent/src/coscribe/runtime/models/catalog.json` only (generated).

## How it was checked

`update_model_catalog.py` fetched models.dev, rebuilt the catalog and compared it with the
previous snapshot. The summary below lists additions, removals and capability changes.

## Follow-ups

Review removals and changed capabilities before merging. Correct inaccurate entries in
`office-agent/src/coscribe/runtime/models/overrides.json`.

## Not verified

The refresh does not call individual model providers or confirm their reported capabilities.

## What changed in models.dev

{summary}"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, help="also write the changes here, as Markdown")
    parser.add_argument("--pr-body", type=Path, help="write the pull request description here")
    args = parser.parse_args()

    old = json.loads(CATALOG_PATH.read_text(encoding="utf-8")) if CATALOG_PATH.exists() else {}
    new = trim(fetch())
    CATALOG_PATH.write_text(dumps(new), encoding="utf-8")
    lines = changes(old, new) or ["No change."]
    summary = "\n".join(lines) + "\n"
    print(summary, end="")
    if args.summary:
        args.summary.write_text(summary, encoding="utf-8")
    if args.pr_body:
        args.pr_body.write_text(pr_body(summary), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
