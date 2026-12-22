"""Print the Coscribe MCP release version after checking that every place agrees on it.

    python scripts/mcp_release_version.py [--require-unpublished]

The version comes from `packages/coscribe-mcp/server.json`. Exit 1, naming each mismatch,
unless the six packages' `pyproject.toml` versions, the adapter's exact engine pins, the
manifest's package version and a `## <version>` CHANGELOG heading that is not marked
unreleased all match it, and the README names the manifest's server on an `mcp-name:` line
(the Registry reads it from PyPI). With `--require-unpublished`, also exit 1 when PyPI already has
`coscribe-mcp` at that version, so a release run cannot reuse a published number.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[1] / "packages"
ADAPTER = "coscribe-mcp"
ENGINES = (
    "coscribe-dashboard",
    "coscribe-docx",
    "coscribe-pdf",
    "coscribe-pptx",
    "coscribe-xlsx",
)


def check(packages: Path = PACKAGES) -> tuple[str, list[str]]:
    """Return the manifest's version and every place that disagrees with it."""
    adapter = packages / ADAPTER
    manifest = json.loads((adapter / "server.json").read_text(encoding="utf-8"))
    version = str(manifest.get("version", ""))
    problems: list[str] = []
    if not version:
        return version, ["server.json has no version"]

    entries = [
        p for p in manifest.get("packages", [])
        if p.get("registryType") == "pypi" and p.get("identifier") == ADAPTER
    ]
    if len(entries) != 1:
        problems.append(f"server.json lists {len(entries)} PyPI {ADAPTER} packages, not 1")
    elif entries[0].get("version") != version:
        problems.append(
            f"server.json package version {entries[0].get('version')} is not {version}"
        )

    pins: dict[str, str] = {}
    for name in (ADAPTER, *ENGINES):
        project = tomllib.loads(
            (packages / name / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]
        if project.get("version") != version:
            problems.append(f"{name} version {project.get('version')} is not {version}")
        if name == ADAPTER:
            for requirement in project.get("dependencies", []):
                match = re.fullmatch(r"\s*(coscribe-[a-z]+)\s*(.*?)\s*", requirement)
                if match:
                    pins[match[1]] = match[2]
    for engine in ENGINES:
        if pins.get(engine) != f"=={version}":
            problems.append(
                f"{ADAPTER} pins {engine} as {pins.get(engine) or 'nothing'}, not =={version}"
            )

    name = manifest.get("name", "")
    readme = (adapter / "README.md").read_text(encoding="utf-8")
    # The Registry requires the name to end at a boundary, so a longer name does not count.
    if not re.search(rf"mcp-name: {re.escape(name)}(?![\w.-])", readme):
        problems.append(f"README.md has no 'mcp-name: {name}' line")

    changelog = (adapter / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = re.search(rf"^## {re.escape(version)}(?:[ \t]+(.*))?$", changelog, re.MULTILINE)
    if not heading:
        problems.append(f"CHANGELOG.md has no '## {version}' heading")
    elif "unreleased" in (heading[1] or "").lower():
        problems.append(f"CHANGELOG.md still marks {version} unreleased")
    return version, problems


def published(version: str) -> bool:
    url = f"https://pypi.org/pypi/{ADAPTER}/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=30):
            return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--require-unpublished", action="store_true")
    args = parser.parse_args()
    version, problems = check()
    if not problems and args.require_unpublished and published(version):
        problems.append(f"PyPI already has {ADAPTER} {version}")
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
