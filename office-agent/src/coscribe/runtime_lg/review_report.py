"""ReviewWork's report in CheckDocument's shape: findings by place (`page`, `slide`, `sheet` and
`cell`, or `part`), each with a severity, the problem, and evidence and a fix where the reviewer
gave them, so the model fixes a review's findings and the person opens them the same way."""

from __future__ import annotations

import json
import posixpath
from collections.abc import Sequence
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage

from ..tool_titles import current_tool_name, original_tool_id
from .messages import extract_text, starts_a_turn, tool_result_value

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


# Measured on two decks (#1341, 2026-12-20): every review came back with warnings only, and each
# one still cost a full edit, rebuild and preview round of the main model, which re-sends the
# whole conversation per call; that loop, not the reviewer, was most of a deck's time.
NO_ERRORS_NEXT = (
    "No errors: deliver without another build or review. A warning is yours to judge; "
    "name any you leave in your answer."
)


def review_report(
    reply: str,
    file_path: str,
    read_file: bool,
    saw_previews: bool,
    had_evidence: bool,
    *,
    layout_issue: str = "",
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
    if layout_issue:
        report["not_checked"]["layout"] = layout_issue
    elif not any(finding and finding["severity"] == "error" for finding in findings):
        report["next"] = NO_ERRORS_NEXT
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


def _review_key(file_path: str) -> str:
    path = file_path.strip().replace("\\", "/")
    return posixpath.normpath(path) if path else ""


def reviews_this_turn(messages: Sequence[Any]) -> list[str]:
    """The file each finished ReviewWork call since the user's last
    request checked ("" for none), oldest first."""
    return [key for key, _ in _reviews_this_turn(messages)]


def last_review_found_no_errors(messages: Sequence[Any], file_path: str) -> bool:
    """Whether this turn's latest review of `file_path` came back as a report with no error
    finding: reviewing it again could only repeat warnings the model may leave."""
    key = _review_key(file_path)
    if not key:
        # Reviews without a file (a sub-agent's work, a risky action) are not of the same work.
        return False
    results = [result for reviewed, result in _reviews_this_turn(messages) if reviewed == key]
    if not results:
        return False
    report = tool_result_value(results[-1].content)
    # Only a report this tool validated says "clean": a reviewer's own JSON passed on as text
    # (findings in another shape) may still name a problem.
    return (
        isinstance(report, dict)
        and report.get("next") == NO_ERRORS_NEXT
        and isinstance(report.get("findings"), list)
        and all(
            isinstance(finding, dict) and finding.get("severity") == "warning"
            for finding in report["findings"]
        )
    )


def _reviews_this_turn(messages: Sequence[Any]) -> list[tuple[str, ToolMessage]]:
    start = next(
        (i + 1 for i in range(len(messages) - 1, -1, -1) if starts_a_turn(messages[i])),
        0,
    )
    turn = messages[start:]
    calls = {
        call["id"]: call["args"]
        for message in turn
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    }
    return [
        (_review_key(str(calls.get(message.tool_call_id, {}).get("file_path", ""))), message)
        for message in turn
        if isinstance(message, ToolMessage)
        and current_tool_name(message.name or "") == "ReviewWork"
    ]


# What the work observed: script output and what was read or searched.
# Bookkeeping tools (tasks, tool search, skills) show nothing about the data.
_EVIDENCE_EXCLUDED = frozenset({"search_tools", "use_tool", "read_skill_file"})
_EVIDENCE_EXTRA = frozenset({"list_files", "get_file_info", "web_search", "read_web_page"})
_EVIDENCE_CHARS = 24_000
_EVIDENCE_MIN_ENTRY_CHARS = 300


def _is_evidence(name: str) -> bool:
    name = original_tool_id(name)
    if name in _EVIDENCE_EXCLUDED:
        return False
    return name in _EVIDENCE_EXTRA or name.startswith(("read_", "search_", "run_"))


def evidence_log(messages: Sequence[Any]) -> str:
    """The conversation's tool results that observed something, oldest
    first, each labelled with what was run or read and clipped so the
    whole log fits in `_EVIDENCE_CHARS`. Empty when nothing was observed.

    An invented finding in a deliverable reads as plausibly as a real one;
    only a record of what the work actually saw tells them apart."""
    calls: dict[str | None, Any] = {
        call["id"]: call
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    }
    entries: list[tuple[str, str]] = []
    for message in messages:
        if not isinstance(message, ToolMessage) or not _is_evidence(message.name or ""):
            continue
        args = calls.get(message.tool_call_id, {}).get("args", {})
        label = next(
            (str(args[key]) for key in ("description", "path", "query", "url") if args.get(key)),
            "",
        )
        body = extract_text(message.content) or str(message.content)
        entries.append((f"{message.name}({label[:120]})", body))
    if not entries:
        return ""
    per_entry = max(_EVIDENCE_CHARS // len(entries), _EVIDENCE_MIN_ENTRY_CHARS)
    return "\n\n".join(
        f"[{index}] {head}\n{body if len(body) <= per_entry else body[:per_entry] + ' [...]'}"
        for index, (head, body) in enumerate(entries, 1)
    )
