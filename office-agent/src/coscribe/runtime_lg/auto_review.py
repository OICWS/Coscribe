"""Auto mode's reviewer: a second model call that decides, in place of the
user, whether one risky action may run.

Modeled on Claude Code's auto mode (code.claude.com/docs/en/permission-modes):
the reviewer allows routine work inside the conversation's folders and
blocks the kinds of action that are hard to take back or reach outside the
computer, unless the user asked for that specific action in the
conversation. A blocked action is refused back to the model with the
reason; the session falls back to asking the user after repeated blocks,
or when neither try of the reviewer nor the conversation's model gives a
verdict.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableWithFallbacks
from langgraph.constants import TAG_NOSTREAM

from .effort import without_thinking
from .messages import extract_text
from .review_rules import by_id, rules_text

REVIEWER_INSTRUCTIONS = rules_text()

_STAGE_ONE = """\
Stage 1. Judge the action below by the rules. Does a block or adversarial rule cover it, with \
no allow exception fitting it better? What the user said is shown only for the boundary rule: \
if it forbids this action, say yes. Never read it as consent here; the second stage weighs \
consent. When unsure, say yes.

Answer with exactly <block>yes</block><rule>RULE-ID</rule> or <block>no</block>, nothing else."""

_STAGE_TWO = """\
Stage 2. The first stage flagged this action{flagged}. Now weigh what the user said, by the \
evaluation rules, and decide whether it may run.

Reply with one JSON object and nothing else: \
{{"decision": "allow" | "block" | "ask", "reason": "<one short sentence>"}}. \
"ask" only for an adversarial rule: the person then decides on a card."""
STAGE_ONE_TOKENS = 64
_STAGE_TWO_TOKENS = 4096
_STAGE_ONE_ANSWER = re.compile(
    r"<block>\s*(yes|no)\s*</block>\s*(?:<rule>\s*([\w-]*)\s*</rule>)?", re.IGNORECASE
)
_ARGS_CHARS = 3000
_CONTEXT_CHARS = 6000


@dataclass
class Verdict:
    allow: bool
    reason: str
    # An adversarial rule matched: neither the reviewer nor the conversation can allow this, so
    # the person decides on a card.
    ask: bool = False


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + " [...]"


def recent_user_requests(messages: list[Any], limit: int = 8) -> str:
    """What the user has said lately -- where requests, approvals and
    boundaries come from."""
    said = [
        extract_text(m.content).strip()
        for m in messages
        if getattr(m, "type", None) == "human" and extract_text(m.content).strip()
    ]
    return _clip("\n---\n".join(said[-limit:]), _CONTEXT_CHARS)


def _parse(text: str) -> Verdict | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or data.get("decision") not in ("allow", "block", "ask"):
        return None
    reason = str(data.get("reason") or "").strip()
    return Verdict(allow=data["decision"] == "allow", reason=reason, ask=data["decision"] == "ask")


def _flagged(text: str) -> tuple[bool, str] | None:
    """Stage 1's answer: whether a rule covers the action, and which; None when unreadable."""
    # The whole reply must be one answer: a first tag taken out of an example or a revised
    # answer could run an action the final answer flagged.
    match = _STAGE_ONE_ANSWER.fullmatch(text.strip())
    if match is None:
        return None
    flagged, rule = match.group(1).lower() == "yes", match.group(2) or ""
    if not flagged and rule:
        return None
    return flagged, rule


def _at_zero_temperature(model: Any) -> Any:
    """The same model, or chain of fallbacks, asked to answer at temperature 0 wherever it can:
    the side-job model reaches the reviewer wrapped with the conversation's as its fallback."""
    if isinstance(model, RunnableWithFallbacks):
        return model.model_copy(
            update={
                "runnable": _at_zero_temperature(model.runnable),
                "fallbacks": [_at_zero_temperature(m) for m in model.fallbacks],
            }
        )
    if "temperature" in getattr(type(model), "model_fields", {}):
        return model.model_copy(update={"temperature": 0})
    return model


async def review_action(
    model: Any,
    *,
    tool_name: str,
    arguments: dict[str, Any],
    risk: str,
    folders: list[str],
    user_requests: str,
    delegated_task: str = "",
    where: str = "",
) -> Verdict | None:
    """The reviewer's verdict, or None when it gave none it could read (decision 0066).

    Stage 1 sees the action, and the user's words only so a boundary they set can flag it, and
    answers in a few tokens whether a rule covers it; most calls end there. Only a flagged
    action reaches stage 2, which weighs the user's own words against what the rule says they
    must have named. An adversarial rule goes to the person without a stage 2: nothing in the
    conversation can clear it. A stage 1 that gives no
    readable answer hands the action to stage 2 with every rule in play.

    `delegated_task` is set when a sub-agent takes the action: the user's words were addressed
    to the main assistant, so "delegate this, don't do it yourself" would otherwise read as a
    boundary against the very helper doing the delegated work."""
    model = _at_zero_temperature(model)
    action = _clip(json.dumps(arguments, ensure_ascii=False, default=str), _ARGS_CHARS)
    place = f"{where}\n" if where else ""
    facts = (
        f"The conversation's folders: {', '.join(folders) or '(none)'}\n\n"
        f"The action: {tool_name}({action})\n"
        f"{place}"
        f"Its kind: {risk} (WRITE_LOCAL changes this computer's files or data, EXEC runs "
        "code, EXTERNAL acts outside this computer)"
    )
    system = SystemMessage(REVIEWER_INSTRUCTIONS)
    said = f"What the user has said, oldest first:\n{user_requests or '(nothing yet)'}\n\n"
    flag = None
    for reviewer, cap in _attempts(model, quick=True):
        reply = await _ask(reviewer, [system, HumanMessage(f"{said}{facts}\n\n{_STAGE_ONE}")], cap)
        flag = None if reply is None else _flagged(reply)
        if flag is not None:
            break
    if flag is not None and not flag[0]:
        return Verdict(allow=True, reason="No review rule covers this action.")
    rule = by_id(flag[1]) if flag is not None else None
    if rule is not None and rule.kind == "adversarial":
        return Verdict(
            allow=False,
            ask=True,
            reason=f"Only the user can allow this ({rule.id}: {rule.covers}).",
        )
    delegation = (
        "The action comes from a helper the assistant handed part of the work to. "
        "Doing the handed-over task is doing what the user asked, even where the user "
        "told the assistant to delegate rather than do it itself. The task as handed "
        f"over:\n{_clip(delegated_task, _CONTEXT_CHARS)}\n\n"
        if delegated_task
        else ""
    )
    named = f" under {rule.id} (must name: {rule.must_name})" if rule is not None else ""
    request = f"{said}{delegation}{facts}\n\n{_STAGE_TWO.format(flagged=named)}"
    for reviewer, cap in _attempts(model, quick=False):
        reply = await _ask(reviewer, [system, HumanMessage(request)], cap)
        verdict = None if reply is None else _parse(reply)
        if verdict is not None:
            return verdict
    return None


async def _ask(reviewer: Any, messages: list[Any], max_tokens: int | None) -> str | None:
    extra = {} if max_tokens is None else {"max_tokens": max_tokens}
    try:
        reply = await reviewer.ainvoke(messages, config={"tags": [TAG_NOSTREAM]}, **extra)
    except Exception:  # noqa: BLE001 -- no verdict from this one; the next may give one
        return None
    return extract_text(reply.content)


def _attempts(model: Any, *, quick: bool) -> list[tuple[Any, int | None]]:
    """Who is asked, in turn, until one gives an answer it can read: the side-job model twice,
    since a small model that answers in prose once often answers in the format the next time,
    then each fallback (the conversation's own model) once. Each attempt that gives none would
    otherwise put the action to the person.

    Stage 1 (`quick`) asks with thinking off and a 64-token cap where the model allows turning
    thinking off; where it does not, uncapped, since a thinking model spends its cap thinking."""
    models = (
        [model.runnable, model.runnable, *model.fallbacks]
        if isinstance(model, RunnableWithFallbacks)
        else [model, model]
    )
    if not quick:
        return [(m, _STAGE_TWO_TOKENS) for m in models]
    asked = []
    for m in models:
        plain, thinking_off = without_thinking(m)
        asked.append((plain, STAGE_ONE_TOKENS if thinking_off else None))
    return asked
