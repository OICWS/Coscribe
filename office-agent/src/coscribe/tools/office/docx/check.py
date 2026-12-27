"""A finished Word file's findings for CheckDocument: headers and footers that Word can't read, and
tracked changes and comments still in it, which a reader sees in the margin and the file's author
rarely means to send."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from coscribe_docx.package import Package, W

from ._review import read_review
from ._tracked import OTHER_CHANGES, TEXT, other_changes, revisions

_EXAMPLES = 3
# Every kind of tracked change by local name: text insertions and deletions, then the rest.
REVISION_KINDS = ("ins", "del", *OTHER_CHANGES)


def review_findings(path: Path) -> list[dict[str, Any]]:
    """Raises what the reader raises for a file it cannot read as a Word document."""
    review = read_review(path.read_bytes())
    findings = _header_and_footer_findings(path)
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


def _header_and_footer_findings(path: Path) -> list[dict[str, Any]]:
    """What makes Word call a file unreadable though it renders elsewhere: a header or footer
    declared as another kind of part, or two of one kind and type in a section."""
    package = Package(path.read_bytes())
    faults = []
    for kind in ("header", "footer"):
        wanted = f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml"
        faults += [
            (f"a {kind} is declared as another kind of part: {given or 'none'}", name)
            for name, given in package.types(kind)
            if given.lower() != wanted
        ]
    sections = [
        node
        for node in package.document.iter(f"{W}sectPr")
        if node.getparent().tag != f"{W}sectPrChange"
    ]
    for number, section in enumerate(sections, 1):
        for kind in ("header", "footer"):
            types = Counter(
                node.get(f"{W}type", "default") for node in section.iter(f"{W}{kind}Reference")
            )
            faults += [
                (f"a section has {count} {name} {kind}s", f"section {number}")
                for name, count in types.items()
                if count > 1
            ]
    return [
        {
            "severity": "error",
            "where": {"part": where},
            "problem": problem,
            "evidence": where,
            "fix": "keep one of each kind and type in a section, declared as a header or footer; "
            "Word may refuse to open the file",
        }
        for problem, where in faults
    ]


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
