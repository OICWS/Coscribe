"""Deferred tool loading for the top-level coordinator graph: a small,
always-bound "core" tool set plus a `ToolSearch(query)` gateway and a
`UseTool(name, arguments)` runner for the rest -- the fix for the real,
measured cost `runtime_lg/README.md`'s "Tool-loading context cost" section
found (~27k tokens of tool JSON schema alone, out of coscribe's own 95
built-in tools). The two-tier shape follows Anthropic's Tool Search Tool,
this environment's own `ToolSearch`, and `claude-code-best/claude-code`'s
`CORE_TOOLS` + `SearchExtraTools`/`ExecuteExtraTool` pair.

**Why the tool list never changes mid-conversation.** Providers cache the
prompt by prefix and the tool list comes before the messages, so binding a
tool that `ToolSearch` found made the provider re-read the whole
conversation uncached (22-56% of a long DeepSeek task, ROADMAP Phase 8cj).
So `ToolSearch` returns the best matches' descriptions *and parameter
schemas* as its result (the weaker ones as a name and a line, fetched in
full by searching that name), and the model runs one through `UseTool`. Normal
requests send the core set plus those two tools. One accounting-loss retry
may add the latest fully searched tools for that invocation only; this is
not a change to the conversation's fixed tool list.

**Why every other layer still sees the real tool name.** Approvals, hooks,
the audit log and the chat's tool rows are all keyed on the name of the
call that ends up in the message history. The middleware therefore does
two translations around each model call: the model's `UseTool(name, args)`
becomes `name(args)` as it comes back (before the approval middleware
reads it), and a stored call to a tool that isn't bound is shown to the
model as `UseTool(name, args)` again, so what it reads back matches what
it wrote. Both are pure functions of the message list, so they hold across
replays, resumes and reconnects with no new state to checkpoint.

**Why this restricts `ModelRequest.tools`, not `create_agent`'s own
`tools=` list.** `create_agent`'s `tools` fixes the *complete* set
`ToolNode` will recognize and run; a deferred tool must be in it or it could
never execute. `request.override(tools=...)` narrows what one request
advertises -- the mechanism `langchain.agents.middleware`'s own
`LLMToolSelectorMiddleware` uses. Interrupt gating is computed once from the
full tool list at graph-build time (`build_langgraph_agent`'s
`approval_tool_names`), independent of what a request advertised.

**Why lexical scoring, not embeddings.** At ~115 built-in tools, with names
unusually literal (`add_pptx_*`, `read_*`), term overlap plus a
name-substring bonus finds the right tool; `claude-code-best`'s shipped
TF-IDF implementation reaches the same conclusion at a similar scale.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Iterable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Annotated, Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse
from langchain.tools import InjectedState
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    AnyMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool

from ..tool_titles import TOOL_TITLES, current_tool_call, current_tool_name, former_tool_names
from .certain_arguments import certain_arguments
from .connector_results import selected_arguments, with_references
from .first_read import with_edit_tools
from .messages import starts_a_turn
from .search_words import query_words, tokenize

# Always sent, alongside the caller's core tools: without them nothing
# deferred could be found or run.
SEARCH_TOOLS_NAME = "ToolSearch"
USE_TOOL_NAME = "UseTool"

# Name tokens count 3x a description token's weight -- same ratio
# `claude-code-best`'s own real `SearchExtraToolsTool` search index uses
# (name=3.0, description=1.0 in its field-weight table), read live from
# its source before choosing this.
_NAME_TOKEN_WEIGHT = 3.0
_DESCRIPTION_TOKEN_WEIGHT = 1.0
# A query matching a tool's name as a literal substring (e.g. "pptx"
# inside "AddShape") is a much stronger signal than incidental
# token overlap -- weighted well above what pure token-overlap scoring
# could produce for a single short query, so it reliably wins ties.
_NAME_SUBSTRING_BONUS = 5.0
_MAX_RESULTS = 8
# A full match (description and parameter schema) costs 1,000 to 4,000 characters; measured on
# the 89 queries of tests/test_tool_search_recall.py, the tool asked for was among the first three
# in 82, so the rest come back as a name and a line and cost a further search only when wanted.
_FULL_RESULTS = 3
_SUMMARY_CHARACTERS = 160
# "e.g. a deck" or "pages, etc. by title" is not the end of a sentence.
_SENTENCE_END = re.compile(
    r"(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<!\bvs)(?<!\bapprox)[.?!]\s", re.IGNORECASE
)
# A result carries each match's full parameter schema, so a weak match costs
# tokens for nothing. Measured on the real catalog: without these, a search
# for "run python script" also returned AddLink and DeleteFile.
# Matches under this share of the best match's score, or under the floor,
# are left out.
_MIN_SHARE_OF_BEST = 0.4
_MIN_SCORE = 2.0


def _tool_name(tool: Callable[..., Any] | BaseTool) -> str:
    # Deliberately a local copy of agent.py's identical helper, not an
    # import from it -- agent.py imports *this* module (to attach
    # DeferredToolMiddleware/build_search_tools_tool), so importing back
    # from it here would be circular. Same trivial lookup either way: a
    # plain function's `__name__` vs. a BaseTool's `.name`.
    return str(getattr(tool, "name", None) or getattr(tool, "__name__", ""))


@dataclass(frozen=True)
class _ToolEntry:
    name: str
    description: str
    name_tokens: tuple[str, ...]
    description_tokens: tuple[str, ...]
    # The words of the tool's old ids (decision 0063): they match like its name, but do not make
    # it a longer name, which would rank it below the tools it competes with.
    former_tokens: tuple[str, ...] = ()


def _tool_description(tool: Callable[..., Any] | BaseTool) -> str:
    description = getattr(tool, "description", None)
    if description:
        return str(description).strip()
    return (getattr(tool, "__doc__", None) or "").strip()


# "DeleteFile" must match "delete file"; a connector's camelCase name ("createIssue") splits too.
_PASCAL_BREAK = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _build_entry(tool: Callable[..., Any] | BaseTool) -> _ToolEntry:
    name = _tool_name(tool)
    description = _tool_description(tool)
    own = tuple(dict.fromkeys(tokenize(_PASCAL_BREAK.sub(" ", name))))
    former = dict.fromkeys(tokenize(" ".join(former_tool_names(name))))
    return _ToolEntry(
        name=name,
        description=description,
        name_tokens=own,
        description_tokens=tuple(tokenize(description)),
        former_tokens=tuple(token for token in former if token not in own),
    )


def _score(entry: _ToolEntry, query_tokens: Sequence[str], query_lower: str) -> float:
    # Presence, not counts: a long description that repeats "pptx" or
    # "cells" ten times isn't ten times more relevant, and counting ranked EditSlideXml
    # above recalc_xlsx (RecalculateSpreadsheet's old id) for "edit xlsx cells format".
    score = 0.0
    if query_lower and query_lower in entry.name.lower():
        score += _NAME_SUBSTRING_BONUS
    in_name = 0
    for token in set(query_tokens):
        named = token in entry.name_tokens or token in entry.former_tokens
        in_name += named
        score += _NAME_TOKEN_WEIGHT * named
        score += _DESCRIPTION_TOKEN_WEIGHT * (token in entry.description_tokens)
    # Among names that hold the same words of the query, the one that is little else comes
    # first: "powerpoint" is WritePresentation before AddShapeEffect.
    return score + (min(1.0, in_name / len(entry.name_tokens)) if in_name else 0.0)


def _summary(description: str) -> str:
    """The description's first sentence, enough to tell whether the tool is the one wanted."""
    # A line that wraps after a hyphen ("UTF-8-\n text") joins without a space.
    paragraph = re.sub(r"-\n\s*", "-", description.split("\n\n", 1)[0])
    first = " ".join(paragraph.split())
    end = _SENTENCE_END.search(first)
    if end:
        first = first[: end.start() + 1]
    if len(first) > _SUMMARY_CHARACTERS:
        cut = first[: _SUMMARY_CHARACTERS - 1]
        first = (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" -,;:") + "…"
    return first


# When no built-in speaks the query's language, start with an existing-file editor.
# Keep this small: the rest of the results still come from the ordinary search.
_FILE_DEFAULTS = {
    "pdf": ("EditPdf", "WritePdf"),
    "docx": ("ReplaceDocumentText", "WriteDocument"),
    "xlsx": ("EditSpreadsheet", "WriteCells"),
    "pptx": ("EditSlideText", "WritePresentation"),
    "text": ("MultiEdit",),
    "image": ("ViewImage",),
}
_FILE_TOOLS_WITHOUT_ALIAS = {"ShowSpreadsheetChart": "xlsx", "InsertWordDesign": "docx"}


def _turn_source(state: dict[str, Any] | None) -> str:
    # Stop at the latest request even if it has no file. Text can imitate the viewer note.
    for message in reversed((state or {}).get("messages", [])):
        if starts_a_turn(message):
            file = message.response_metadata.get("coscribe_open_file")
            kind = file.get("type") if isinstance(file, dict) else None
            if kind in ("png", "jpeg", "gif", "webp", "bmp", "ico", "avif"):
                return "image"
            if kind in ("markdown", "csv", "tsv", "html", "svg", "json"):
                return "text"
            return kind if isinstance(kind, str) else ""
    return ""


def _source_matches(scored: list[tuple[float, _ToolEntry]], source: str) -> list[_ToolEntry]:
    # The registered aliases carry the original formats (add_pptx_chart, add_docx_chart).
    # A connector's similar name or description can't confer that priority.
    defaults = _FILE_DEFAULTS[source]
    native = [
        (score, entry)
        for score, entry in scored
        if entry.name in defaults
        or source in entry.former_tokens
        or _FILE_TOOLS_WITHOUT_ALIAS.get(entry.name) == source
    ]
    registered = max((s for s, e in scored if e.name in TOOL_TITLES), default=0.0)
    if registered < _MIN_SCORE:
        by_name = {entry.name: entry for _, entry in native}
        return [by_name[name] for name in defaults if name in by_name]
    # Keep the normal floor within built-ins. A clear request for another tool still wins,
    # and hundreds of similarly named connector tools cannot raise the built-in floor.
    floor = max(_MIN_SCORE, registered * _MIN_SHARE_OF_BEST)
    native.sort(
        key=lambda pair: (pair[0], pair[1].name == defaults[0], -len(pair[1].name_tokens)),
        reverse=True,
    )
    return [entry for score, entry in native if score >= floor]


def _ranked(
    entries: Sequence[_ToolEntry], query: str, source: str = ""
) -> list[tuple[_ToolEntry, bool]]:
    """The matches for `query`, best first, each with whether it is the tool the query names.

    A weaker match tells the model to search for its name, so that name must bring the tool
    back first: an exact name sorts before any score. It stays out of the score so that the
    floor, a share of the best score, is the same as for the words of an ordinary query (a
    connector tool named "search" must not drop everything else for the word "search"). Equal
    scores go to the name that is little else, since a rank can decide who gets a schema. A
    tool's old id (decision 0063) is searched as its current one: a skill may still name it."""
    # A model that knows what it needs asks for several names at once ("CopyFile, ViewImage").
    # As words they match nothing in a name, so each is looked up by itself.
    by_name = {entry.name.lower(): entry for entry in entries}
    asked = dict.fromkeys(current_tool_name(w).lower() for w in re.split(r"[\s,;]+", query) if w)
    if len(asked) > 1 and all(name in by_name for name in asked):
        return [(by_name[name], True) for name in asked]
    query = current_tool_name(query.strip())
    # A tool's name among other words counts as the words it is made of, as names do.
    query_tokens = sorted(query_words(_PASCAL_BREAK.sub(" ", query)))
    query_lower = query.strip().lower()
    scored = [(_score(entry, query_tokens, query_lower), entry) for entry in entries]
    best = max((score for score, _ in scored), default=0.0)
    floor = max(_MIN_SCORE, best * _MIN_SHARE_OF_BEST)
    exact = {entry.name for _, entry in scored if entry.name.lower() == query_lower}
    kept = [pair for pair in scored if pair[0] >= floor or pair[1].name in exact]
    kept.sort(
        key=lambda pair: (pair[1].name in exact, pair[0], -len(pair[1].name_tokens)), reverse=True
    )
    if not exact and query_lower and source in _FILE_DEFAULTS:
        preferred = _source_matches(scored, source)
        names = {entry.name for entry in preferred}
        return [(entry, False) for entry in preferred] + [
            (entry, False) for _, entry in kept if entry.name not in names
        ]
    return [(entry, entry.name in exact) for _, entry in kept]


def _parameters_schema(tool: Callable[..., Any] | BaseTool) -> dict[str, Any]:
    """The tool's argument schema the way the model would have been sent it
    as a bound tool: ToolNode wraps a plain function with `tool()` too."""
    from langchain_core.tools import tool as create_tool
    from langchain_core.utils.function_calling import convert_to_openai_tool

    wrapped = tool if isinstance(tool, BaseTool) else create_tool(tool)
    return dict(convert_to_openai_tool(wrapped)["function"].get("parameters", {}))


def _in_full(tool: Callable[..., Any] | BaseTool) -> dict[str, Any]:
    return {
        "name": _tool_name(tool),
        "description": _tool_description(tool),
        "parameters": _parameters_schema(tool),
    }


def build_search_tools_tool(
    deferred_tools: Sequence[Callable[..., Any] | BaseTool],
) -> Callable[..., Any]:
    """Return the `ToolSearch` tool, indexed once over `deferred_tools`
    (everything *not* in `CORE_TOOL_NAMES` -- see `build_langgraph_agent`'s
    own `defer_tools` wiring for how the split is made). The index is
    built once per call, not per search -- cheap either way at this
    tool count, but no reason to re-tokenize every description on every
    query within one conversation."""
    entries = [_build_entry(tool) for tool in deferred_tools]
    tools_by_name = {_tool_name(tool): tool for tool in deferred_tools}
    index = _catalog_index(deferred_tools)

    def search_tools(
        query: str, state: Annotated[dict[str, Any] | None, InjectedState] = None
    ) -> str:
        """Find a tool that isn't in your tool list by keyword -- most
        tools start hidden to keep this conversation's context small. The
        best matches come back with their description and parameter schema;
        run one with UseTool(name, arguments). Weaker matches come back as
        a name and a line: search for that name to get its schema. Always try this before assuming
        something can't be done -- it almost certainly has a tool, just
        not one listed yet.

        Args:
            query: keywords describing what you need, e.g. "pptx chart"
                or "background script". A tool name substring (e.g.
                "pptx") works well since most tool names are literal
                about what they do.
        """
        matches = _ranked(entries, query, _turn_source(state))[:_MAX_RESULTS]
        # A search by name fetches the schemas it names; the neighbours are only a reminder.
        full = sum(named for _, named in matches) or _FULL_RESULTS
        return json.dumps(
            [
                _in_full(tools_by_name[entry.name])
                if rank < full
                else {"name": entry.name, "summary": _summary(entry.description)}
                for rank, (entry, _) in enumerate(matches)
            ]
        )

    if index:
        # The model can't search for what it doesn't know exists; a short
        # map of what's hidden (not the schemas) costs little context.
        search_tools.__doc__ = (search_tools.__doc__ or "") + "\n\n" + index
    search_tools.__name__ = SEARCH_TOOLS_NAME
    return search_tools


def build_use_tool_tool() -> Callable[..., Any]:
    """The `UseTool` tool. A call to a known tool never runs this body --
    the middleware rewrites it to the real call as it leaves the model -- so
    only a mistaken name reaches it."""

    def use_tool(name: str, arguments: dict[str, Any]) -> str:
        """Run a tool that ToolSearch found, by its exact name, with the
        arguments its parameter schema describes.

        Args:
            name: the tool's name, as ToolSearch returned it.
            arguments: the tool's arguments as an object, matching its
                parameter schema.
        """
        return (
            f"There is no tool named {name!r}. Use ToolSearch to find the exact name "
            "of what you need."
        )

    use_tool.__name__ = USE_TOOL_NAME
    return use_tool


_INDEX_EXAMPLES = 6


def _catalog_index(tools: Sequence[Callable[..., Any] | BaseTool]) -> str:
    """What the hidden tools are, by group: each built-in category and
    each connector, with a count and a few names to search by."""
    from ..runtime import get_tool_metadata

    groups: dict[str, list[str]] = {}
    for tool in tools:
        category = get_tool_metadata(tool).category or "other"  # type: ignore[arg-type]
        connector = category.removeprefix("mcp:")
        label = f"connector {connector}" if connector != category else category
        groups.setdefault(label, []).append(_tool_name(tool))
    if not groups:
        return ""
    lines = ["Hidden tools you can find with this, by group:"]
    for label, names in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        step = max(1, len(names) // _INDEX_EXAMPLES)
        examples = ", ".join(names[::step][:_INDEX_EXAMPLES])
        count = f"{len(names)} tool" + ("" if len(names) == 1 else "s")
        lines.append(f"- {label} ({count}), e.g. {examples}")
    return "\n".join(lines)


def bound_tool_names(core_tool_names: Iterable[str]) -> set[str]:
    """The tools whose schemas every request sends."""
    return {*core_tool_names, SEARCH_TOOLS_NAME, USE_TOOL_NAME}


def unwrap_use_tool_call(name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The (name, args) a `UseTool` call stands for; any other call, or a
    malformed `UseTool` one, comes back unchanged. A history saved before the rename (decision
    0063) still calls it `use_tool`."""
    if current_tool_name(name) != USE_TOOL_NAME:
        return name, args
    inner = args.get("name")
    inner_args = args.get("arguments")
    if isinstance(inner_args, str):
        # Some models send the arguments object as a JSON string.
        try:
            inner_args = json.loads(inner_args)
        except json.JSONDecodeError:
            return name, args
    nested = isinstance(inner, str) and current_tool_name(inner) == USE_TOOL_NAME
    if isinstance(inner, str) and not nested and isinstance(inner_args, dict):
        return inner, inner_args
    return name, args


def _retarget_calls(
    message: AIMessage, targets: dict[str, tuple[str, dict[str, Any]]]
) -> AIMessage:
    """A copy of `message` whose tool calls with these ids carry the given
    name and arguments, in every place a provider adapter might read them
    from: `tool_calls`, Anthropic's `tool_use` content blocks, and
    OpenAI's raw `additional_kwargs["tool_calls"]`."""
    calls = [
        {**call, "name": targets[call["id"]][0], "args": targets[call["id"]][1]}
        if call["id"] in targets
        else call
        for call in message.tool_calls
    ]
    update: dict[str, Any] = {"tool_calls": calls}
    if isinstance(message.content, list):
        update["content"] = [
            {**block, "name": targets[block["id"]][0], "input": targets[block["id"]][1]}
            if isinstance(block, dict)
            and block.get("type") == "tool_use"
            and block.get("id") in targets
            else block
            for block in message.content
        ]
    raw = message.additional_kwargs.get("tool_calls")
    if isinstance(raw, list):
        update["additional_kwargs"] = {
            **message.additional_kwargs,
            "tool_calls": [
                {
                    **item,
                    "function": {
                        **item.get("function", {}),
                        "name": targets[item["id"]][0],
                        "arguments": json.dumps(targets[item["id"]][1], ensure_ascii=False),
                    },
                }
                if isinstance(item, dict) and item.get("id") in targets
                else item
                for item in raw
            ],
        }
    if isinstance(message, AIMessageChunk):
        update["tool_call_chunks"] = []
    return message.model_copy(update=update)


def run_found_tools_directly(message: AIMessage, known_names: set[str]) -> AIMessage:
    """Turns the model's `UseTool(name, arguments)` calls into `name(arguments)`
    for tools that exist, so everything after the model sees the real call.
    An unknown name stays a `UseTool` call and gets its error from the tool. A tool's old id,
    called directly or through `UseTool`, runs the tool under its current one (decision 0063):
    a skill, a recorded eval or the model's own memory can still name it."""
    targets: dict[str, tuple[str, dict[str, Any]]] = {}
    for call in message.tool_calls:
        name, args = current_tool_call(*unwrap_use_tool_call(call["name"], call["args"]))
        if name != call["name"] and name in known_names and call["id"]:
            targets[call["id"]] = (name, args)
    return _retarget_calls(message, targets) if targets else message


def _with_current_call_names(
    message: AIMessage, history: Sequence[AnyMessage] | None = None
) -> AIMessage:
    targets = {}
    for call in message.tool_calls:
        name, args = current_tool_call(call["name"], call["args"])
        if history is not None:
            args = certain_arguments(name, args)
            selected = selected_arguments(history, name, args)
            if selected is None:
                return AIMessage(
                    content=(
                        "That connector result is unavailable in this conversation. "
                        "Find it again before using it in the document."
                    )
                )
            args = selected
        if call["id"] and (name != call["name"] or args != call["args"]):
            targets[call["id"]] = name, args
    return _retarget_calls(message, targets) if targets else message


def with_current_tool_names(messages: Sequence[AnyMessage]) -> list[AnyMessage]:
    """The history with each call to a tool renamed since (decision 0063), and its result,
    under the tool's current id, so the model is never shown an id its tool list lacks."""
    shown: list[AnyMessage] = []
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:
            message = _with_current_call_names(message)
        elif isinstance(message, ToolMessage) and message.name:
            current = current_tool_name(message.name)
            if current != message.name:
                message = message.model_copy(update={"name": current})
        shown.append(message)
    return shown


def renamed_tools_in_request(request: ModelRequest[Any]) -> ModelRequest[Any]:
    """The request with its history under current tool ids. Installed whether or not tools are
    deferred, outside the deferral middleware, which reads the names to decide what to proxy."""
    messages = with_current_tool_names(request.messages)
    return request.override(messages=[with_references(m) for m in messages])


def renamed_tools_in_reply(
    request: ModelRequest[Any],
    response: ModelResponse[Any] | AIMessage,
) -> ModelResponse[Any] | AIMessage:
    """The model's reply with a call by a tool's old id made under its current one, and arguments
    it got nearly right under their own names, so the approvals and the tool node see a call
    they know."""
    # Context editing clears older artifacts from request.messages. Only the conversation's
    # retained results can establish what a connector reference means.
    history = request.state["messages"]
    if isinstance(response, AIMessage):
        return _with_current_call_names(response, history)
    result = [
        _with_current_call_names(m, history) if isinstance(m, AIMessage) else m
        for m in response.result
    ]
    return replace(response, result=result)


def show_unbound_calls_as_use_tool(
    messages: Sequence[AnyMessage], bound_names: set[str]
) -> list[AnyMessage]:
    """The history as the model should read it: calls to tools that aren't in
    the request's tool list, and their results, as the `UseTool` calls it
    made them with."""
    shown: list[AnyMessage] = []
    proxied: set[str] = set()
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:
            targets = {
                call["id"]: (USE_TOOL_NAME, {"name": call["name"], "arguments": call["args"]})
                for call in message.tool_calls
                if call["name"] not in bound_names and call["id"]
            }
            if targets:
                proxied.update(targets)
                message = _retarget_calls(message, targets)
        elif isinstance(message, ToolMessage) and message.tool_call_id in proxied:
            message = message.model_copy(update={"name": USE_TOOL_NAME})
        shown.append(message)
    return shown


def _request_tool_allowed(tool: Any, allowed_names: set[str]) -> bool:
    # A plain dict entry in request.tools is a provider-native tool spec
    # (e.g. a vendor's own built-in web-search/code-interpreter tool
    # dict), not one of coscribe's own callables -- always passed
    # through unfiltered rather than guessed at, since it has no `.name`
    # this module's own CORE_TOOL_NAMES/deferred split could ever have
    # been written against in the first place.
    if isinstance(tool, dict):
        return True
    return getattr(tool, "name", None) in allowed_names


# Only the enclosing deferral middleware can supply actual graph tools.
# The context is task-local and is reset even when the model raises.
_full_request: ContextVar[ModelRequest[Any] | None] = ContextVar(
    "deferred_tool_request", default=None
)


def _full_search_names(content: Any) -> set[str]:
    if not isinstance(content, str):
        return set()
    try:
        entries = json.loads(content)
    except ValueError:
        return set()
    if not isinstance(entries, list):
        return set()
    return {
        entry["name"]
        for entry in entries
        if isinstance(entry, dict)
        and isinstance(entry.get("name"), str)
        and isinstance(entry.get("description"), str)
        and isinstance(entry.get("parameters"), dict)
    }


def _latest_search_names(messages: Sequence[AnyMessage]) -> set[str]:
    """Only paired, successful full schemas from the latest search batch."""
    results: dict[str, set[str]] = {}
    for message in reversed(messages):
        if starts_a_turn(message):
            break
        if isinstance(message, ToolMessage) and message.name == SEARCH_TOOLS_NAME:
            if message.status == "success":
                results[message.tool_call_id] = _full_search_names(message.content)
        if isinstance(message, AIMessage):
            ids = [call["id"] for call in message.tool_calls if call["name"] == SEARCH_TOOLS_NAME]
            if ids:
                return set().union(*(results.get(key or "", set()) for key in ids))
    return set()


def retry_with_found_tools(request: ModelRequest[Any]) -> ModelRequest[Any]:
    """Temporarily advertise real, just-searched tools on this one retry."""
    full = _full_request.get()
    if full is None or full.model is not request.model or full.state is not request.state:
        return request
    names = _latest_search_names(request.messages)
    bound = {getattr(tool, "name", None) for tool in request.tools}
    extras = [
        tool for tool in full.tools if isinstance(tool, BaseTool) and tool.name in names - bound
    ]
    return request.override(tools=[*request.tools, *extras]) if extras else request


class DeferredToolMiddleware(AgentMiddleware):
    """Narrows `request.tools` to `core_tool_names` plus `ToolSearch` and
    `UseTool`, translates between the model's `UseTool` calls and the
    real tool calls everything else sees, and shows an Office format's usual
    edit tools with its first read (`first_read.py`) -- see this module's own docstring.
    Filters whatever `request.tools` already contains rather than holding its
    own copy of the full tool list, so it can never drift from what
    `create_agent` was actually given."""

    def __init__(self, core_tool_names: Iterable[str]) -> None:
        super().__init__()
        self._bound = bound_tool_names(core_tool_names)

    def _narrowed(self, request: ModelRequest[Any]) -> ModelRequest[Any]:
        hidden = {
            _tool_name(tool): tool
            for tool in request.tools
            if not isinstance(tool, dict) and not _request_tool_allowed(tool, self._bound)
        }
        messages = with_edit_tools(request.messages, hidden, _in_full)
        return request.override(
            tools=[tool for tool in request.tools if _request_tool_allowed(tool, self._bound)],
            messages=show_unbound_calls_as_use_tool(messages, self._bound),
        )

    def _translated(
        self, request: ModelRequest[Any], response: ModelResponse[Any] | AIMessage
    ) -> ModelResponse[Any] | AIMessage:
        known = {name for tool in request.tools if (name := getattr(tool, "name", None))}
        if isinstance(response, AIMessage):
            return run_found_tools_directly(response, known)
        result = [
            run_found_tools_directly(m, known) if isinstance(m, AIMessage) else m
            for m in response.result
        ]
        return replace(response, result=result)

    def wrap_model_call(
        self, request: ModelRequest[Any], handler: Callable[[ModelRequest[Any]], ModelResponse[Any]]
    ) -> ModelResponse[Any] | AIMessage:
        return self._translated(request, handler(self._narrowed(request)))

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any] | AIMessage]],
    ) -> ModelResponse[Any] | AIMessage:
        token = _full_request.set(request)
        try:
            response = await handler(self._narrowed(request))
        finally:
            _full_request.reset(token)
        return self._translated(request, response)
