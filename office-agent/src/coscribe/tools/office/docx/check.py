"""A finished Word file's findings for CheckDocument: tracked changes and comments still in it,
which a reader sees in the margin and the file's author rarely means to send."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

from lxml import etree

from ._review import _OTHER_CHANGES, W, read_review

_EXAMPLES = 3
# The parts besides the body that hold text a reader sees, and so can hold tracked changes.
_STORIES = re.compile(r"word/(header\d*|footer\d*|footnotes|endnotes)\.xml")
# Every kind of tracked change by local name: text insertions and deletions, then the rest.
REVISION_KINDS = ("ins", "del", *_OTHER_CHANGES)
# A Strict OOXML file names the same elements in its own namespace.
_STRICT_W = "{http://purl.oclc.org/ooxml/wordprocessingml/main}"
_CHANGE_TAGS = tuple(f"{ns}{name}" for ns in (W, _STRICT_W) for name in REVISION_KINDS)


def review_findings(path: Path) -> list[dict[str, Any]]:
    """Raises what the reader raises for a file it cannot read as a Word document."""
    review = read_review(path.read_bytes())
    findings = []
    changes = review["changes"]
    elsewhere = changes_outside_the_body(path)
    count = len(changes) + review["other_changes"] + sum(elsewhere.values())
    if count:
        examples = [
            f"{'inserted' if c['kind'] == 'insert' else 'deleted'} {c['text']!r}"
            + (f" under {c['under']!r}" if c["under"] else "")
            for c in changes[:_EXAMPLES]
        ] + [f"{n} in {part}" for part, n in elsewhere.items()]
        findings.append(
            {
                "severity": "warning",
                "where": {"part": "tracked changes"},
                "problem": f"{count} tracked changes are still in the document",
                **({"evidence": "; ".join(examples)} if examples else {}),
                "fix": "accept or reject them (AcceptTrackedChanges, RejectTrackedChanges), "
                "unless the reader is meant to review them",
            }
        )
    open_comments = [c for c in review["comments"] if not c["done"]]
    if open_comments:
        findings.append(
            {
                "severity": "warning",
                "where": {"part": "comments"},
                "problem": f"{len(open_comments)} open comments are still in the document",
                "evidence": "; ".join(
                    f"{c['author'] or 'someone'} on {c['anchor']!r}: {c['text']!r}"
                    for c in open_comments[:_EXAMPLES]
                ),
                "fix": "resolve or delete them, unless the reader is meant to answer them",
            }
        )
    return findings


def changes_outside_the_body(path: Path) -> dict[str, int]:
    """Tracked changes by part, for each header, footer and note part that has any."""
    found = {}
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            story = _STORIES.fullmatch(name)
            if story is None:
                continue
            root = etree.fromstring(archive.read(name))
            count = sum(1 for _ in root.iter(*_CHANGE_TAGS))
            if count:
                found[story.group(1)] = count
    return found
