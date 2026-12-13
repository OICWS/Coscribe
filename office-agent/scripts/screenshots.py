"""A pull request that changes the frontend shows screenshots in its description.

    python scripts/screenshots.py --base <sha> --head <sha>      # description in PR_BODY

When the diff touches `office-agent/frontend/src/` outside test files, the description must hold
an image (`![..](..)`, `[..](..)` or `<img`) under `## Screenshots`, or the line
`Screenshots: none (<why>)` for a change with nothing visible. Exit 1 otherwise. A change outside
the frontend is not checked. The `PR text` workflow runs it on the description after
`strip_footer.py`.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FRONTEND = "office-agent/frontend/src/"
TEST_FILE = re.compile(r"(\.(test|spec)\.[jt]sx?$)|(/(__tests__|tests)/)")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
HEADING = re.compile(r"^##\s+(.*?)\s*$", re.MULTILINE)
IMAGE = re.compile(r"\[[^\]]*\]\(\s*[^)\s]+[^)]*\)|<img\b", re.IGNORECASE)
NONE_LINE = re.compile(r"^\s*Screenshots:\s*none\s*\(\s*\S[^)]*\)", re.MULTILINE | re.IGNORECASE)


def needs_screenshots(paths: list[str]) -> bool:
    """True when a changed path is frontend code that is not a test."""
    return any(p.startswith(FRONTEND) and not TEST_FILE.search(p) for p in paths)


def _screenshots_section(body: str) -> str:
    """The text under `## Screenshots`, up to the next `## ` heading."""
    matches = list(HEADING.finditer(body))
    for i, match in enumerate(matches):
        if match.group(1).lower() == "screenshots":
            end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
            return body[match.end() : end]
    return ""


def has_screenshots(body: str) -> bool:
    """An image under `## Screenshots`, or a `Screenshots: none (<why>)` line, comments ignored.

    The template's own comment is removed first, so its wording can never satisfy the check."""
    text = COMMENT.sub("", body)
    return bool(IMAGE.search(_screenshots_section(text)) or NONE_LINE.search(text))


def changed_paths(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", "-M", f"{base}...{head}"],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args(argv)
    if not needs_screenshots(changed_paths(args.base, args.head)):
        print("No frontend code changed; screenshots are not required.")
        return 0
    if has_screenshots(os.environ.get("PR_BODY", "")):
        print("The description shows screenshots or says why there are none.")
        return 0
    print(
        "::error::This pull request changes office-agent/frontend/src/. Under `## Screenshots` "
        "add an image (before and after; light and dark where colours changed), or, for a "
        "change with nothing visible, one line: `Screenshots: none (<why>)`."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
