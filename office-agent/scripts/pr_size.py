"""Warn about a pull request over the size one review can follow. It never fails the check.

    python scripts/pr_size.py --base SHA --head SHA

office-agent/CLAUDE.md asks for one area and about 600 changed lines. Lock files, JSON catalogs,
images and the shipping log are not counted: nobody reviews them line by line.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

ABOUT = 600
NOT_COUNTED = re.compile(r"(^|/)uv\.lock$|package-lock\.json$|\.json$|\.svg$|^docs/log/")


def changed_lines(numstat: str) -> int:
    """Added plus removed lines of `git diff --numstat`, binaries and uncounted files left out."""
    total = 0
    for line in numstat.splitlines():
        added, removed, path = line.split("\t", 2)
        if added != "-" and not NOT_COUNTED.search(path):
            total += int(added) + int(removed)
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args(argv)
    numstat = subprocess.check_output(
        ["git", "diff", "--numstat", "--no-renames", f"{args.base}...{args.head}"], text=True
    )
    lines = changed_lines(numstat)
    print(f"{lines} changed lines are counted.")
    if lines > ABOUT:
        print(
            f"::warning::This pull request changes {lines} lines and one review follows about "
            f"{ABOUT}. Split it, or say in the description why it has to land as one."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
