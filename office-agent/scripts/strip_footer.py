"""Removes the footer a cloud coding session appends to a pull request's or issue's description.

    python scripts/strip_footer.py repos/<owner>/<repo>/pulls/<n>
    python scripts/strip_footer.py repos/<owner>/<repo>/issues/<n>

The hosted GitHub integration adds a "Generated with [Claude Code]" line and a session link at
the end of every description it writes, and adds it again on each later write, so deleting it by
hand does not stick. The `PR text` workflow runs this before `signature-lines` reads the
description, and `strip-footer.yml` runs it on issues. Only trailing footer lines are removed:
a header at the top (the projects' attribution comment and "Requested by" line) is kept.

The edit is made with the workflow's GITHUB_TOKEN, whose events start no workflow run, so it
cannot loop. A token that may not write (a fork's pull request) leaves the description as it is
and says so; the check then reports the footer as before.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request

GENERATED = re.compile(r"^[\W_]*generated (with|by) \[?claude code\b", re.IGNORECASE)
SESSION_LINK = re.compile(r"^\s*<?https://claude\.ai/code/session_[\w-]*>?\s*$")
RULE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")


def strip(body: str) -> str:
    """The body without its trailing generated footers (stacked ones too), else unchanged."""
    lines = body.splitlines(keepends=True)
    found = False
    while True:
        end = len(lines)
        hit = False
        while end and (
            not lines[end - 1].strip()
            or GENERATED.match(lines[end - 1])
            or SESSION_LINK.match(lines[end - 1])
        ):
            hit = hit or bool(lines[end - 1].strip())
            end -= 1
        if not hit:
            break
        found = True
        above = end
        while above and not lines[above - 1].strip():
            above -= 1
        if above and RULE.match(lines[above - 1]):
            end = above - 1
        lines = lines[:end]
    return "".join(lines).rstrip() if found else body


def _api(method: str, path: str, payload: dict[str, str] | None = None) -> dict[str, object]:
    request = urllib.request.Request(
        f"{os.environ.get('GITHUB_API_URL', 'https://api.github.com')}/{path}",
        method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        result: dict[str, object] = json.load(response)
        return result


def main(path: str) -> int:
    # Read now, not from the event: the session may have written the body again since.
    body = _api("GET", path).get("body") or ""
    assert isinstance(body, str)
    cleaned = strip(body)
    if cleaned == body:
        print("No generated footer.")
        return 0
    try:
        _api("PATCH", path, {"body": cleaned})
    except urllib.error.HTTPError as error:
        print(f"::warning::Could not remove the generated footer ({error.code}).")
        return 0
    print("Removed the generated footer.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
