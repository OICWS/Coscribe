"""The last completed model call, with its provider total and estimated contributions.

Diagnostics retain counts and references to the agent's fixed configuration, never
a transcript or tool results. Expensive schema estimates run only on opening the panel.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any

from ..runtime_lg import build_search_tools_tool, build_use_tool_tool, chat_turn, tool_name
from ..tools import format_skill_listing
from .turn_text import usage_event, usage_is_estimated


def _encoder() -> Any:
    from tiktoken.registry import ENCODINGS

    # get_encoding may download a vocabulary. Opening the panel must work offline.
    return ENCODINGS.get("cl100k_base")


def count_text_tokens(text: str) -> int:
    if not text:
        return 0
    try:
        if encoder := _encoder():
            return len(encoder.encode_ordinary(text))
    except Exception:
        pass
    return max(1, len(text.encode("utf-8", errors="replace")) // 4)


def memory_reference(name: str, text: str, revision: str | None = None) -> tuple[str, int, str]:
    return (
        name,
        count_text_tokens(text),
        revision or hashlib.sha256(text.encode(errors="replace")).hexdigest(),
    )


def tool_schema_items(tools: Sequence[Any]) -> list[dict[str, Any]]:
    from langchain_core.utils.function_calling import convert_to_openai_tool

    items = []
    for tool in tools:
        try:
            size = count_text_tokens(json.dumps(convert_to_openai_tool(tool)))
        except Exception:
            # A diagnostic must not prevent the rest of the panel from opening.
            continue
        items.append({"name": tool_name(tool), "tokens": size})
    return items


def _memory_items(memory: Sequence[tuple[str, int, str]]) -> list[dict[str, Any]]:
    # Changed notes can appear several times in a request. Each copy costs tokens.
    items: dict[tuple[str, str], dict[str, Any]] = {}
    for name, tokens, revision in memory:
        item = items.setdefault((name, revision), {"name": name, "revision": revision, "tokens": 0})
        item["tokens"] += tokens
        if name.startswith(".coscribe/memory/"):
            item["file"] = name.removeprefix(".coscribe/memory/")
    return list(items.values())


def _skill_items(listing: str) -> list[dict[str, Any]]:
    return [
        {"name": line.partition(": ")[0], "tokens": count_text_tokens("- " + line)}
        for line in listing.split("\n- ")[1:]
    ]


def _category(key: str, label: str, tokens: int) -> dict[str, Any]:
    return {"key": key, "label": label, "tokens": tokens}


def _fit_budget(rows: list[dict[str, Any]], budget: int) -> None:
    # Providers use different tokenizers. Cumulative rounding keeps every expanded
    # group consistent with its row, even when the provider total is much lower.
    estimated = sum(row["tokens"] for row in rows)
    if not estimated or estimated == budget:
        return
    cumulative = allocated = 0
    for row in rows:
        cumulative += row["tokens"]
        target = cumulative * budget // estimated
        row["tokens"] = target - allocated
        allocated = target


def build_context_breakdown(
    *,
    instructions: str,
    skills_listing: str,
    base_tools: list[Any],
    mcp_tools: list[Any],
    context_window: int,
    auto_compact_threshold: float,
    last_total_tokens: int | None,
    last_total_estimated: bool = False,
    memory: Sequence[tuple[str, int, str]] = (),
    deferred_base: Sequence[Any] = (),
    deferred_mcp: Sequence[Any] = (),
) -> dict[str, Any]:
    prompt = instructions.replace(skills_listing, "", 1) if skills_listing else instructions
    loaded = {
        "system_tools": tool_schema_items(base_tools),
        "mcp_tools": tool_schema_items(mcp_tools),
        "memory_files": _memory_items(memory),
        "skills": _skill_items(skills_listing),
    }
    groups = [
        {"key": key, "items": items, "deferred": False} for key, items in loaded.items() if items
    ]
    for key, tools in (
        ("system_tools_deferred", deferred_base),
        ("mcp_tools_deferred", deferred_mcp),
    ):
        if tools:
            groups.append({"key": key, "items": tool_schema_items(tools), "deferred": True})

    def cost(key: str) -> int:
        return sum(item["tokens"] for item in loaded[key])

    categories = [
        _category("system_tools", "System tools", cost("system_tools")),
        _category("mcp_tools", "MCP tools", cost("mcp_tools")),
        _category("system_prompt", "System prompt", count_text_tokens(prompt)),
        _category("skills", "Skills", count_text_tokens(skills_listing)),
        _category("memory_files", "Memory files", cost("memory_files")),
    ]
    estimated = sum(c["tokens"] for c in categories)
    total_tokens = last_total_tokens or estimated
    total_is_estimated = not last_total_tokens or last_total_estimated
    if estimated > total_tokens:
        _fit_budget(categories, total_tokens)
    for category in categories:
        _fit_budget(loaded.get(category["key"], []), category["tokens"])
    return {
        "context_window": context_window,
        "total_tokens": total_tokens,
        "total_is_estimated": total_is_estimated,
        "has_usage": not total_is_estimated,
        "compact_auto": max(1, int(context_window * auto_compact_threshold)),
        "groups": groups,
        "categories": [
            _category("messages", "Messages and other", max(0, total_tokens - estimated)),
            *categories,
            _category("free_space", "Free space", max(0, context_window - total_tokens)),
        ],
    }


@dataclass(frozen=True)
class ContextSnapshot:
    model: str
    root: str
    window: int
    instructions: str
    tools: Sequence[Any]
    connector_names: frozenset[str]
    bound_names: frozenset[str]
    threshold: float
    usage: chat_turn.UsageMetadata | None = None
    memory: tuple[tuple[str, int, str], ...] = ()

    def observed(self, request: Any, response: Any) -> ContextSnapshot:
        """Capture the usage alongside the post-deferral tools and post-compaction
        memory references of this call, before another response can replace it."""
        replies = getattr(response, "result", [response])
        usage = next(
            (r.usage_metadata for r in replies if getattr(r, "usage_metadata", None)), None
        )
        memory = tuple(
            reference
            for message in request.messages
            if chat_turn.is_human(message)
            and message.response_metadata.get("coscribe_root") == self.root
            for reference in message.response_metadata.get("coscribe_memory", ())
        )
        return replace(
            self,
            bound_names=frozenset(tool_name(t) for t in request.tools),
            usage=usage,
            memory=memory,
        )

    @cached_property
    def breakdown(self) -> dict[str, Any]:
        # Use the listing bound in this request, even if skills on disk changed since.
        start = self.instructions.find(format_skill_listing([]))
        listing = self.instructions[start:].split("\n\n", 1)[0] if start >= 0 else ""
        base: list[Any] = []
        mcp: list[Any] = []
        held_base: list[Any] = []
        held_mcp: list[Any] = []
        for tool in self.tools:
            name = tool_name(tool)
            sent, held = (mcp, held_mcp) if name in self.connector_names else (base, held_base)
            (sent if name in self.bound_names else held).append(tool)
        if held_base or held_mcp:
            base.extend([build_search_tools_tool([*held_base, *held_mcp]), build_use_tool_tool()])
        result = build_context_breakdown(
            instructions=self.instructions,
            skills_listing=listing,
            base_tools=base,
            mcp_tools=mcp,
            deferred_base=held_base,
            deferred_mcp=held_mcp,
            context_window=self.window,
            auto_compact_threshold=self.threshold,
            last_total_tokens=self.usage["total_tokens"] if self.usage else None,
            last_total_estimated=self.usage is not None and usage_is_estimated(self.usage),
            memory=self.memory,
        )
        if self.usage:
            result.update(
                (k, v)
                for k, v in usage_event(self.usage).items()
                if k not in {"type", "total_tokens"}
            )
        return dict(result, model=self.model)
