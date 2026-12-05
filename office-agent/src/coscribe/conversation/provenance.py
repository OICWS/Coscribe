"""Auto mode's provenance check (decision 0067): a web address that carries what the
conversation read from the person's files or accounts goes to the reviewer, though reading a
page is otherwise never gated. A page read, a browser visit and a search are the ways data can
leave without any tool that sends: the address itself is the message."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote_plus

from ..runtime_lg import SEARCH_TOOLS_NAME, unwrap_use_tool_call
from ..tool_titles import current_tool_name

# The tools that only read, and the argument the outside world receives. Keyed by the id each
# stands for now, so a renamed id (decision 0063) still finds its tool.
CARRIERS = {
    current_tool_name(name): argument
    for name, argument in (
        ("WebFetch", "url"),
        ("OpenPage", "url"),
        ("WebSearch", "query"),
    )
}
# What a tool's result counts as public: a page or search result is not the person's data.
_PUBLIC_CATEGORIES = ("web", "browser")
# A name, a word or a number long enough not to turn up by chance: four letters, four digits,
# or two Chinese characters.
_PIECE = re.compile(r"[^\W\d_]{4,}|\d{4,}|[一-鿿]{2,}")
# Fewer than this many pieces is a word or a year shared by chance, not a record.
_ENOUGH = 2
_SCHEME = re.compile(r"^\s*[a-z][a-z0-9+.-]*://", re.IGNORECASE)
# A tool's own description, found by tool search, is not the person's data.
_NOT_READS = (SEARCH_TOOLS_NAME,)
_SHOWN = 8


def carried(sent: str, reads: str, said: str) -> list[str]:
    """The pieces of `sent` (an address or a search) that come from what the conversation read
    in the person's files or accounts and not from what the user said; empty unless there are
    enough of them to be the person's data rather than a coincidence."""
    # The whole address counts, the host too: a subdomain reaches the site's DNS and server.
    sent = _SCHEME.sub("", sent)
    reads, said = reads.lower(), said.lower()
    pieces = list(dict.fromkeys(_PIECE.findall(unquote_plus(sent))))
    found = [piece for piece in pieces if piece.lower() in reads and piece.lower() not in said]
    return found if len(found) >= _ENOUGH else []


def carried_note(name: str, args: dict[str, Any], reads: str, said: str) -> str | None:
    """What the reviewer is told when a reading call's address carries the person's data, or
    None when it does not, or the tool sends nothing out."""
    argument = CARRIERS.get(current_tool_name(name))
    value = args.get(argument) if argument else None
    if not isinstance(value, str):
        return None
    found = carried(value, reads, said)
    if not found:
        return None
    return (
        f"The {argument} carries text this conversation read from the user's files or "
        f"accounts, not from the web: {', '.join(found[:_SHOWN])}."
    )


async def _conversation(host: Any) -> tuple[str, str]:
    """What the conversation read outside the web, and what the user said."""
    state = await host.lg_agent.aget_state(host.config)
    messages = list(state.values.get("messages", [])) if state.values else []
    catalog = host.tool_catalog()
    # A result is named by the call it answers, which `UseTool` wraps around the real tool.
    called = {
        call["id"]: unwrap_use_tool_call(call["name"], call["args"])[0]
        for message in messages
        if message.type == "ai"
        for call in getattr(message, "tool_calls", None) or []
    }
    reads, said = [], []
    for message in messages:
        if message.type == "tool":
            tool = current_tool_name(called.get(message.tool_call_id) or message.name or "")
            category = getattr(catalog.get(tool), "category", None)
            if tool not in _NOT_READS and category not in _PUBLIC_CATEGORIES:
                reads.append(str(message.content))
        elif message.type == "human" and not message.additional_kwargs.get("notice"):
            said.append(str(message.content))
    return "\n".join(reads), "\n".join(said)


async def decide_ungated(
    decider: Any, audit_log: Any, name: str, args: dict[str, Any], websocket: Any
) -> dict[str, Any]:
    """An ungated call reached here only to be held: it runs, unless Auto mode is on and its
    address carries the person's data, when the reviewer decides as for a gated call."""
    if current_tool_name(name) not in CARRIERS or not decider._auto_review_active():
        return {"type": "approve"}
    note = carried_note(name, args, *await _conversation(decider._host))
    if note is None:
        return {"type": "approve"}
    decision, reviewer_note = await decider._auto_review_decision(
        audit_log, name, args, websocket, note
    )
    if decision is not None:
        return dict(decision)
    because = "auto_review_blocked" if decider._host._auto_paused else "auto_review_no_answer"
    return dict(
        await decider._ask_person_only(audit_log, name, args, websocket, because, reviewer_note)
    )
