"""A finished Word file's findings for CheckDocument: tracked changes and comments still in it,
which a reader sees in the margin and the file's author rarely means to send."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from coscribe_docx.package import Package

from ._review import read_review
from ._tracked import OTHER_CHANGES, TEXT, other_changes, revisions

_EXAMPLES = 3
# Every kind of tracked change by local name: text insertions and deletions, then the rest.
REVISION_KINDS = ("ins", "del", *OTHER_CHANGES)


def review_findings(path: Path) -> list[dict[str, Any]]:
    """Raises what the reader raises for a file it cannot read as a Word document."""
    review = read_review(path.read_bytes())
    findings = []
    changes = review["changes"]
    count = len(changes) + review["other_changes"]
    if count:
        elsewhere = changes_outside_the_body(path)
        # A change of text says more than the end of the paragraph it stands in.
        body = sorted((c for c in changes if "part" not in c), key=lambda c: "of" in c)
        examples = [
            f"{'inserted' if c['kind'] == 'insert' else 'deleted'} "
            + (f"{c['of']} " if c.get("of", TEXT) != TEXT else "")
            + repr(c["text"])
            + (f" under {c['under']!r}" if c["under"] else "")
            for c in body[:_EXAMPLES]
        ] + [f"{n} in {part}" for part, n in elsewhere.items()]
        findings.append(
            {
                "severity": "warning",
                "where": {"part": "tracked changes"},
                "problem": f"{count} tracked changes are still in the document",
                **({"evidence": "; ".join(examples)} if examples else {}),
                "fix": "accept or reject them (AcceptTrackedChanges, RejectTrackedChanges, which "
                "name those that only Word can settle), unless the reader is meant to review them",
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
    package = Package(path.read_bytes(), body=False)
    found: dict[str, int] = {}
    for revision in revisions(package):
        if revision.original is None:
            found[revision.part] = found.get(revision.part, 0) + 1
    for (part, _), count in other_changes(package).items():
        found[part] = found.get(part, 0) + count
    return found
