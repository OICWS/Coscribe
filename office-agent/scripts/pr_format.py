"""A pull request follows one format: title, branch and the template's sections.

    python scripts/pr_format.py --title T --branch B --author A      # description in PR_BODY

Checks the title (`[area] goal`), the branch (`<area>/<slug>`) and that the description has the
sections of `.github/PULL_REQUEST_TEMPLATE.md` that every pull request fills in, each with text of
its own. `## Issue` holds `Closes #N`, `Part of #N` or `none: <why>`. `## Screenshots` is left to
`screenshots.py`. Pull requests opened by Dependabot are exempt. Exit 1 with every missing item
listed. The `PR text` workflow runs it on the description after `strip_footer.py`.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

# The one list of areas; office-agent/CLAUDE.md and the templates name the same ones.
AREAS = (
    "runtime",
    "tools",
    "server",
    "workflows",
    "code",
    "secrets",
    "frontend",
    "desktop",
    "docs",
    "ci",
    "evals",
)
REQUIRED_SECTIONS = (
    "What and why",
    "Issue",
    "Area",
    "How it was checked",
    "Follow-ups",
    "Not verified",
)
EXEMPT_AUTHORS = frozenset({"dependabot[bot]"})
TEMPLATE = ".github/PULL_REQUEST_TEMPLATE.md"

_AREA = "|".join(AREAS)
TITLE = re.compile(rf"^\[({_AREA})\]\s+\S")
BRANCH = re.compile(rf"^({_AREA})/[^/\s]\S*$")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
HEADING = re.compile(r"^##\s+(.*?)\s*#*\s*$", re.MULTILINE)
# The template's own checklist, left unticked, is not something the author wrote.
UNTICKED = re.compile(r"^\s*[-*]\s+\[ \]")
ISSUE_LINK = re.compile(
    r"\b(closes|part of)\s+([\w.-]+/[\w.-]+)?#\d+"  # Closes #N, Part of owner/repo#N
    r"|^[ \t]*none:[ \t]*\S",  # none: <why>
    re.IGNORECASE | re.MULTILINE,
)


def sections(body: str) -> dict[str, str]:
    """Each `## ` heading's text up to the next one, comments removed, keyed in lower case."""
    text = COMMENT.sub("", body)
    matches = list(HEADING.finditer(text))
    found: dict[str, str] = {}
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        found.setdefault(match.group(1).lower(), text[match.end() : end])
    return found


def _has_own_text(section: str) -> bool:
    return any(line.strip() and not UNTICKED.match(line) for line in section.splitlines())


def problems(title: str, branch: str, body: str) -> list[str]:
    """Every way the pull request misses the format; empty when it follows it."""
    found: list[str] = []
    areas = ", ".join(AREAS)
    if not TITLE.match(title):
        found.append(f"The title is not `[area] goal` with an area from: {areas}.")
    if not BRANCH.match(branch):
        found.append(f"The branch `{branch}` is not `<area>/<slug>` with an area from: {areas}.")
    present = sections(body)
    for name in REQUIRED_SECTIONS:
        section = present.get(name.lower())
        if section is None:
            found.append(f"`## {name}` is missing.")
        elif not _has_own_text(section):
            found.append(f"`## {name}` has nothing beyond the template.")
        elif name == "Issue" and not ISSUE_LINK.search(section):
            found.append("`## Issue` holds none of `Closes #N`, `Part of #N` or `none: <why>`.")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--title", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--author", default="")
    args = parser.parse_args(argv)
    if args.author in EXEMPT_AUTHORS:
        print(f"Opened by {args.author}; the format is not checked.")
        return 0
    found = problems(args.title, args.branch, os.environ.get("PR_BODY", ""))
    if not found:
        print("The title, branch and description follow the format.")
        return 0
    for item in found:
        print(f"::error::{item}")
    print(f"The format is in {TEMPLATE}; office-agent/CLAUDE.md says how a change reaches main.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
