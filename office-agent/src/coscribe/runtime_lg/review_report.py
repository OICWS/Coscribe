"""ReviewWork's report in CheckDocument's shape: findings by place (`page`, `slide`, `sheet` and
`cell`, or `part`), each with a severity, the problem, and evidence and a fix where the reviewer
gave them, so the model fixes a review's findings and the person opens them the same way."""

from __future__ import annotations

import json
from typing import Any

_PLACES = ("page", "slide", "sheet", "cell", "part")

# The last paragraph of the reviewer's instructions: the shape its answer takes.
REVIEW_ANSWER = """\
Reply with one JSON object and nothing else: {"summary": "<one or two \
sentences: correct, or what is wrong>", "findings": [{"severity": "error" \
or "warning", "where": {"page": n} or {"slide": n} or {"sheet": "<name>", \
"cell": "B4"} or {"part": "<what>"}, "problem": "...", "evidence": "...", \
"fix": "..."}]}. A finding is a specific, concrete problem and where it is, \
not a vague "could be better": an error is something the request needs \
fixed, a warning something to judge. An empty findings list says the work \
looks right.
"""


def review_report(
    reply: str, file_path: str, read_file: bool, saw_previews: bool, had_evidence: bool
) -> dict[str, Any] | None:
    """The reviewer's JSON reply as a report, or None for any reply that is not that object alone
    with every finding readable: the caller then passes the text on, so no part of a review (prose
    beside the object, a finding in another shape) is dropped and read as "no findings"."""
    body = _json_object(reply)
    if body is None or not isinstance(body.get("findings"), list):
        return None
    findings = [_finding(item) for item in body["findings"]]
    if None in findings:
        return None
    given = (
        ("the file", read_file),
        ("the previews", saw_previews),
        ("the evidence log", had_evidence),
    )
    report: dict[str, Any] = {
        "path": file_path,
        "checked": [what for what, was_given in given if was_given] or ["the summary"],
        "not_checked": {},
        "findings": findings,
    }
    if isinstance(body.get("summary"), str) and body["summary"].strip():
        report["summary"] = body["summary"].strip()
    return report


def _json_object(reply: str) -> dict[str, Any] | None:
    # A ```json fence around the object is harmless; any other text beside it may be review.
    text = reply.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text[3:-3].removeprefix("json").strip()
    start, end = text.find("{"), text.rfind("}")
    if start != 0 or end != len(text) - 1:
        return None
    reply = text
    try:
        body = json.loads(reply[start : end + 1])
    except json.JSONDecodeError:
        return None
    return body if isinstance(body, dict) else None


def _finding(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict) or not str(item.get("problem") or "").strip():
        return None
    given = item.get("where")
    where: dict[str, Any] = given if isinstance(given, dict) else {}
    place = {key: where[key] for key in _PLACES if _usable(key, where.get(key))}
    finding: dict[str, Any] = {
        "severity": "error" if item.get("severity") == "error" else "warning",
        "where": place or {"part": "the work"},
        "problem": str(item["problem"]).strip(),
    }
    for key in ("evidence", "fix"):
        if str(item.get(key) or "").strip():
            finding[key] = str(item[key]).strip()
    return finding


def _usable(key: str, value: Any) -> bool:
    if key in ("page", "slide"):
        return isinstance(value, int) and not isinstance(value, bool) and value > 0
    return isinstance(value, str) and bool(value.strip())
