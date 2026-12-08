"""A finished Word file's findings for CheckDocument: tracked changes and comments still in it,
which a reader sees in the margin and the file's author rarely means to send."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ._review import read_review

_EXAMPLES = 3


def review_findings(path: Path) -> list[dict[str, Any]]:
    """Raises what the reader raises for a file it cannot read as a Word document."""
    review = read_review(path.read_bytes())
    findings = []
    changes = review["changes"]
    count = len(changes) + review["other_changes"]
    if count:
        examples = [
            f"{'inserted' if c['kind'] == 'insert' else 'deleted'} {c['text']!r}"
            + (f" under {c['under']!r}" if c["under"] else "")
            for c in changes[:_EXAMPLES]
        ]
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
