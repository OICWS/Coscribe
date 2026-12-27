"""Phase 1 spike: build a LangGraph agent from coscribe's *existing*,
unmodified tool factories (tools/__init__.py) and ToolMetadata tagging
(runtime/types.py) -- proving those two things port over as-is, without
reinventing risk-level/approval tagging or rewriting any tool function.

Not wired into cli.py/web/coordinator.py. See runtime_lg/README.md (or the
plan file this Phase came from) for what this is and isn't proving yet.
"""

from __future__ import annotations

import asyncio
import errno
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    SummarizationMiddleware,
    hook_config,
)
from langchain_core.exceptions import ContextOverflowError
from langchain_core.messages import AIMessage, HumanMessage, ToolCall, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphBubbleUp

from ..runtime import COMPACT_INSTRUCTIONS, get_tool_metadata
from ..tools import WorkspaceScope
from .call_order import CallOrderMiddleware
from .certain_arguments import call_refusal
from .context_editing import clear_old_tool_results_middleware, message_text, notes_in
from .conversation_source import CheckpointConversations
from .dsml_calls import repair_model_response
from .edit_guard import EditGuardMiddleware
from .effects import RecordedEffects
from .messages import (
    pictures_as_user_message,
    starts_a_turn,
    steer_message,
    timed_reply,
    without_reply_times,
)
from .token_limit import TokenLimitMiddleware
from .tool_calls import answer_every_tool_call
from .tool_deferral import (
    DeferredToolMiddleware,
    build_search_tools_tool,
    build_use_tool_tool,
    renamed_tools_in_reply,
    renamed_tools_in_request,
)
from .turn_checks import repeat_note, turn_end


def tool_name(tool: Callable[..., Any] | BaseTool) -> str:
    """A tool's name regardless of its underlying shape -- a plain function
    has `__name__` but no `.name`; a LangChain
    `BaseTool` (Agent/ReviewWork, or an MCP tool converted by
    langchain-mcp-adapters) has `.name` but no `__name__`. Shared here
    rather than duplicated inline in both this module and subagents.py's
    build_delegation_tools, which needs the identical lookup for its own
    tool_names selection."""
    return str(getattr(tool, "name", None) or getattr(tool, "__name__", ""))


_LOCKED_WINERRORS = frozenset({5, 32, 33})  # access denied, sharing/lock violation


def _locked_file_message(exc: Exception) -> str | None:
    """On Windows a file open in Excel/Word/a PDF viewer can't be written or
    replaced, and the raw error ("[WinError 32] ... used by another
    process") sends the model off to chmod it or save somewhere else. Only a
    real OS error counts: the workspace guard's own PermissionError carries
    no errno and says its own thing."""
    if not isinstance(exc, OSError):
        return None
    locked = getattr(exc, "winerror", None) in _LOCKED_WINERRORS or exc.errno in (
        errno.EACCES,
        errno.EBUSY,
        errno.EPERM,
    )
    # os.replace reports the temp file as filename and the real target as
    # filename2.
    target = exc.filename2 or exc.filename
    if not locked or not target:
        return None
    name = Path(str(target)).name
    # Only the person can close the other program, so anything the model tries instead (timers,
    # processes, attributes, the lock file) either loops or damages their file.
    return (
        f"{name} can't be changed right now: it is probably open in another program "
        "(Excel, Word, a PDF viewer) or read-only. End your turn here: tell the user in plain "
        f"words to close {name} and to tell you when to continue. Don't retry it, wait on a "
        "timer, name a program's process, change the file's attributes or touch its ~$ lock "
        "file, and don't save a copy under another name unless they say so. "
        f"({exc})"
    )


_LEGACY_TARGETS = {".doc": "docx", ".xls": "xlsx", ".ppt": "pptx"}


def _unopenable_file_message(request: Any, exc: Exception) -> str | None:
    """The libraries say "File is not a zip file" or "Package not found" for
    a legacy .doc/.xls/.ppt, a damaged file and a password-protected one
    alike; say which it probably is and what to do."""
    kind = type(exc).__name__
    path = str((request.tool_call.get("args") or {}).get("path") or "")
    is_package_error = kind in {"BadZipFile", "PackageNotFoundError", "InvalidFileException"}
    if kind == "PdfiumError" and "password" in str(exc).lower():
        return (
            f"{path or 'This PDF'} is password-protected, so it can't be read. Ask the user "
            "for an unlocked copy."
        )
    if not is_package_error:
        return None
    legacy = _LEGACY_TARGETS.get(Path(path).suffix.lower())
    if legacy is not None:
        return (
            f"{path} is an old-format file ({Path(path).suffix}) this tool can't open. Call "
            f"ConvertFile with to_format='{legacy}' and work on the converted copy."
        )
    return (
        f"{path or 'The file'} isn't a valid Office file: it may be damaged, "
        "password-protected, or saved under the wrong extension. Tell the user rather than "
        "guessing at its contents."
    )


def _tool_error_message(request: Any, exc: Exception) -> ToolMessage:
    tool_call = request.tool_call
    return ToolMessage(
        content=_locked_file_message(exc) or _unopenable_file_message(request, exc) or str(exc),
        tool_call_id=tool_call["id"],
        name=tool_call["name"],
        status="error",
    )


class _ApprovalMiddleware(HumanInTheLoopMiddleware):
    # Paused conversations resume at the node named in their checkpoint.
    name = "HumanInTheLoopMiddleware"

    def __init__(self, refusal: Callable[[str, dict[str, Any]], str], **options: Any) -> None:
        super().__init__(**options)
        self.refusal = refusal

    def _should_interrupt(self, tool_call: ToolCall, *args: Any) -> bool:
        # Refused when it is dispatched (`_CatchToolErrorsMiddleware`), so there is nothing to ask.
        if self.refusal(tool_call["name"], tool_call["args"]):
            return False
        return super()._should_interrupt(tool_call, *args)

    @staticmethod
    def _process_decision(
        decision: Any, tool_call: ToolCall, config: Any
    ) -> tuple[ToolCall | None, ToolMessage | None]:
        call, result = HumanInTheLoopMiddleware._process_decision(decision, tool_call, config)
        # LangChain attributes every rejection to the person. A "respond" decision would
        # lose the error status and the rejection metadata used by delegated tasks.
        if result is not None and decision.get("automatic"):
            result.content = decision["message"]
        return call, result


class _CatchToolErrorsMiddleware(AgentMiddleware):
    """A live-reported bug, not a design choice: `create_agent`'s `ToolNode`
    only converts a tool's raised exception into an error `ToolMessage` (so
    the model can see it and self-correct) for its own `ToolInvocationError`
    -- anything else, including a plain `ValueError`/`FileNotFoundError`
    raised by a tool function's own body, is re-raised (confirmed by
    reading `langgraph.prebuilt.tool_node._default_handle_tool_errors`
    directly: `if isinstance(e, ToolInvocationError): return e.message;
    raise e`). Every built-in coscribe tool raises a plain `ValueError`
    for exactly this kind of expected, retryable failure (a missing file, a
    bad argument) -- `tools/files.py`'s `Read` raising `ValueError(f"File
    does not exist: {path}")` is a completely ordinary code path there, not
    a crash. Under runtime_lg, before this fix, that `ValueError` propagated
    all the way out of `agent.astream()`/`.ainvoke()`, hit
    `_handle_user_message_locked`'s `except Exception` in conversation/session.py,
    and ended the turn immediately with a bare `{"type": "error", ...}` WS
    message -- no `agent_message`, no `tasks_changed`, nothing further, which
    looks exactly like the turn hanging forever from the user's side. Live-
    reported: `Read("sap_login.md")` on a file that doesn't exist
    stopped a turn dead, mid-task.

    Fixed here as `wrap_tool_call`/`awrap_tool_call` middleware (LangChain's
    documented interception point for this -- `create_agent` itself has no
    public parameter to configure `ToolNode`'s own `handle_tool_errors`)
    rather than in every individual tool function: catches whatever the
    handler raises and turns it into an error `ToolMessage` the model can
    see and respond to, same contract `ToolInvocationError` already gets.

    **Both hooks are implemented, deliberately, not just the async one --
    a real bug caught by this project's own tests, not assumed away.**
    `build_langgraph_agent` (this module) is also how `runtime_lg/
    subagents.py`'s `Agent` builds its *child* graph -- and
    `Agent`'s own tool body drives that child graph *synchronously*
    (`sub_agent.invoke(...)`/`sub_agent.get_state(...)`), even though the
    top-level graph it's itself called from always runs async
    (`astream`/`ainvoke`). A first version of this fix defined only
    `awrap_tool_call` (via the single-function `@wrap_tool_call` decorator)
    -- which works for the top-level graph, but the moment a gated tool call
    resolves inside a *sub-agent's* own sync `.invoke()`, LangGraph needs the
    *sync* `wrap_tool_call` hook and raises `NotImplementedError` when only
    the async one exists. That `NotImplementedError`, raised from inside
    `Agent`'s own tool body, then got caught by *this exact
    middleware* on the *parent* graph and silently turned into a bogus
    successful-looking tool result -- `test_concurrent_spawn_agent_
    approvals_resolve_independently` caught it immediately: no `error` WS
    message, no crash, just both sub-agents' files silently never written.
    Subclassing `AgentMiddleware` directly (rather than the decorator, which
    only ever generates one of the two hooks) fixes this properly.

    Critical, live-verified detail: **must not catch `GraphBubbleUp`
    (`GraphInterrupt`'s own base class)** -- `HumanInTheLoopMiddleware`'s
    approval pause is implemented as an exception that propagates up through
    this exact same handler call to signal "pause the graph here," and
    `GraphBubbleUp` is a subclass of `Exception`. A bare `except Exception`
    here would silently swallow a live approval pause and turn it into a
    bogus error tool result instead -- verified this doesn't happen with a
    real `HumanInTheLoopMiddleware` + approval-gated tool call: the
    interrupt still pauses (`state.next` populated) and resumes correctly
    with this middleware installed alongside it."""

    def __init__(
        self,
        after: Callable[[Any, Any], Any] | None = None,
        refusal: Callable[[str, dict[str, Any]], str] | None = None,
    ) -> None:
        super().__init__()
        self.refusal = refusal or call_refusal(())
        # What a successful result goes through on its way back (turn_checks.repeat_note).
        self.after = after or (lambda request, result: result)

    def _refuse(self, request: Any) -> None:
        call = request.tool_call
        if problem := self.refusal(call["name"], call["args"]):
            raise ValueError(problem)

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        try:
            self._refuse(request)
            return self.after(request, handler(request))
        except GraphBubbleUp:
            raise
        except Exception as exc:  # noqa: BLE001 -- exactly the tools/*.py ValueError-for-
            # expected-failure convention this fix exists to feed back to the model, not lose.
            return _tool_error_message(request, exc)

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        try:
            self._refuse(request)
            return self.after(request, await handler(request))
        except GraphBubbleUp:
            raise
        except Exception as exc:  # noqa: BLE001 -- same reasoning as wrap_tool_call above
            return _tool_error_message(request, exc)


def _redact_value(value: Any, redact: Callable[[str], str]) -> Any:
    """Every string anywhere in a JSON-shaped value (a message's content blocks,
    an artifact). Keys are left as they are: two keys blanked to the same text
    would collapse into one entry and lose a value. Other objects pass through:
    nothing here makes one, and it cannot be walked without knowing its type."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_redact_value(item, redact) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item, redact) for item in value)
    if isinstance(value, dict):
        return {key: _redact_value(item, redact) for key, item in value.items()}
    return value


def _redacted(result: Any, redact: Callable[[str], str]) -> Any:
    if isinstance(result, ToolMessage):
        return result.model_copy(
            update={
                "content": _redact_value(result.content, redact),
                "artifact": _redact_value(result.artifact, redact),
            }
        )
    update = getattr(result, "update", None)
    if isinstance(update, dict) and isinstance(update.get("messages"), list):
        messages = [_redacted(m, redact) for m in update["messages"]]
        return replace(result, update={**update, "messages": messages})
    return result


class _RedactToolResultsMiddleware(AgentMiddleware):
    """Every tool's result -- and every error it raised -- passes here before
    it is written to the conversation, so the model, the transcript, the UI
    and the audit log all read the same blanked text. The one place secret
    values are kept out of what the model reads. Outermost, so it also sees
    the error messages `_CatchToolErrorsMiddleware` makes."""

    def __init__(
        self, redact: Callable[[str], str], receipts: RecordedEffects | None = None
    ) -> None:
        self._redact = redact
        self._receipts = receipts

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        def dispatch(call: Any) -> Any:
            return _redacted(handler(call), self._redact)

        if self._receipts is not None:
            return self._receipts.invoke(request, dispatch)
        return dispatch(request)

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        async def dispatch(call: Any) -> Any:
            return _redacted(await handler(call), self._redact)

        if self._receipts is not None:
            return await self._receipts.ainvoke(request, dispatch)
        return await dispatch(request)


def _every_call_answered(request: Any) -> Any:
    """Whatever left a tool call without a result (a stop, a killed app, an
    approval that was never answered), the provider sees every call
    answered: one unanswered call fails the whole request with a 400, and
    the conversation can't go on. A picture a tool returned is moved into a
    user message after the step's results, which every provider that reads
    images accepts."""
    messages, answered = answer_every_tool_call(list(request.messages))
    messages, moved = pictures_as_user_message(messages, request.model)
    return request.override(messages=messages) if answered or moved else request


class _PatchModelCall(AgentMiddleware):
    """Patches each request on its way to the model and the reply on its way back; only those
    are changed, the saved history is left as it is."""

    def __init__(
        self,
        request: Callable[[Any], Any] | None = None,
        response: Callable[[Any, Any], Any] | None = None,
        *,
        reads_files: bool = False,
    ) -> None:
        self._reads_files = reads_files
        self._request = request or (lambda r: r)
        self._response = response or (lambda _, r: r)
        # LangChain refuses two middleware of one name.
        self._name = (request or response or _PatchModelCall).__name__

    @property
    def name(self) -> str:
        return self._name

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        return self._response(request, handler(self._request(request)))

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        # A user's workspace can be on a slow drive.
        patched = (
            await asyncio.to_thread(self._request, request)
            if self._reads_files
            else self._request(request)
        )
        return self._response(request, await handler(patched))


def _completed_response(_request: Any, response: Any) -> Any:
    repaired = repair_model_response(response)
    if isinstance(repaired, AIMessage):
        return timed_reply(repaired)
    return replace(repaired, result=[timed_reply(m) for m in repaired.result])


def _old_tool_ids() -> _PatchModelCall:
    """A tool's old id (decision 0063) reaches it whether tools are deferred or not; outside the
    deferral middleware, which reads the names to choose what to proxy."""
    return _PatchModelCall(renamed_tools_in_request, renamed_tools_in_reply)


def model_calls_this_turn(messages: Sequence[Any]) -> int:
    """The model's replies since the user's last request -- a note added
    mid-turn or an auto-compact summary is a HumanMessage too, not one."""
    count = 0
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            count += 1
        elif starts_a_turn(message):
            break
    return count


class _TurnModelCallLimitMiddleware(AgentMiddleware):
    """Ends a turn after `limit` model calls, counted from the history.
    LangChain's ModelCallLimitMiddleware keeps its run count out of the
    checkpoint, so it starts again at 0 whenever a run resumes after an
    approval -- in Auto mode nearly every step -- and a looping turn never
    reaches it."""

    def __init__(self, limit: int) -> None:
        super().__init__()
        self.limit = limit

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        calls = model_calls_this_turn(state["messages"])
        if calls < self.limit:
            return None
        message = f"Model call limits exceeded: turn limit ({calls}/{self.limit})"
        return {"jump_to": "end", "messages": [AIMessage(content=message)]}

    @hook_config(can_jump_to=["end"])
    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return self.before_model(state, runtime)


class _SteerMiddleware(AgentMiddleware):
    """Puts the notes the user sent during the turn into the conversation
    just before the model's next step, so it reads them without waiting
    for the reply to finish."""

    def __init__(
        self, take_steers: Callable[[], Awaitable[list[tuple[str, list[str], str]]]]
    ) -> None:
        super().__init__()
        self.take_steers = take_steers

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        notes = await self.take_steers()
        if not notes:
            return None
        return {
            "messages": [
                steer_message(text, images, sent_at=sent_at) for text, images, sent_at in notes
            ]
        }


_TOO_LONG = "Could not compact the full history. Try a larger context window."
_AUTO_COMPACT_PROMPT = COMPACT_INSTRUCTIONS + "\n<messages>\n{messages}\n</messages>"


class _CompactMiddleware(SummarizationMiddleware):
    """Summarize the whole visible prefix, beyond LangChain's default last 4,000 tokens.
    Keep a token-bounded tail and restore open tasks from their store on success."""

    def __init__(
        self,
        model: Any,
        trigger_tokens: int,
        open_tasks: Callable[[], str] | None,
        notes: Sequence[str] = (),
        select_messages: Callable[[list[Any]], list[Any]] | None = None,
    ) -> None:
        def prompt(messages: list[Any]) -> str:
            if select_messages:
                with WorkspaceScope.without_scratch():
                    messages = select_messages(messages)
            if not messages:
                raise ValueError("No messages are available to compact.")
            return self._format_summary_prompt(messages)

        def text(reply: AIMessage) -> str:
            if not (summary := reply.text.strip()):
                raise ValueError("The model returned an empty summary. Nothing was compacted.")
            return summary

        # Keep the usual retry policy but skip the fallback that discards the middle.
        def summarize(messages: list[Any], config: RunnableConfig) -> str:
            try:
                return text(self._summary_model.invoke(prompt(messages), config))
            except ContextOverflowError as exc:
                raise ContextOverflowError(_TOO_LONG) from exc

        async def asummarize(messages: list[Any], config: RunnableConfig) -> str:
            request = await asyncio.to_thread(prompt, messages)
            try:
                return text(await self._summary_model.ainvoke(request, config))
            except ContextOverflowError as exc:
                raise ContextOverflowError(_TOO_LONG) from exc

        super().__init__(
            model=model,
            trigger=("tokens", trigger_tokens),
            keep=("tokens", max(1, trigger_tokens // 8)),
            summary_prompt=_AUTO_COMPACT_PROMPT,
            trim_tokens_to_summarize=None,
            summarizer=RunnableLambda(summarize, afunc=asummarize),
        )
        self.open_tasks = open_tasks
        self.notes = list(notes)

    def _with_tasks(self, update: dict[str, Any] | None, state: Any) -> dict[str, Any] | None:
        if update is None:
            return update
        messages = list(update["messages"])
        retained_user_turns = sum(starts_a_turn(message) for message in messages[2:])
        note = self.open_tasks() if self.open_tasks else ""
        # A rule a tool result gave (edit only what was asked) must outlive the summary that
        # replaces the result; the summary is free to leave it out, or to keep it.
        kept = notes_in(self.notes, (message_text(m) for m in messages[1:]))
        lost = [
            n.strip()
            for n in notes_in(self.notes, (message_text(m) for m in state["messages"]))
            if n not in kept
        ]
        note = "\n\n".join(part for part in (note, *lost) if part)
        # [RemoveMessage(all), summary, *kept]: the note goes right after the summary.
        # Notes may also quote tool results. Apply the same gate to the whole prefix.
        provenance = CheckpointConversations.summary_metadata(state["messages"])
        messages[1].response_metadata.update(provenance)
        if note:
            messages.insert(
                2,
                HumanMessage(
                    content=note,
                    response_metadata=provenance,
                    additional_kwargs={"lc_source": "summarization"},
                ),
            )
        messages[1].additional_kwargs["coscribe_compaction"] = {
            "before": len(state["messages"]),
            "after": len(messages) - 1,
            "retained_user_turns": retained_user_turns,
            "tokens_saved": max(
                0,
                count_tokens_approximately(state["messages"])
                - count_tokens_approximately(messages[1:]),
            ),
        }
        return {**update, "messages": messages}

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return self._with_tasks(super().before_model(state, runtime), state)

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return self._with_tasks(await super().abefore_model(state, runtime), state)


def _writer_names(
    tools: Sequence[Callable[..., Any] | BaseTool], risk: str = "WRITE_LOCAL"
) -> set[str]:
    return {
        tool_name(t)
        for t in tools
        if get_tool_metadata(cast(Callable[..., Any], t)).risk_category == risk
    }


def _model_context(
    model: Any,
    trigger_tokens: int | None,
    open_tasks: Callable[[], str] | None,
    tools: Sequence[Callable[..., Any] | BaseTool],
    select_messages: Callable[[list[Any]], list[Any]] | None,
) -> list[Any]:
    """Select current inputs before editing old results or moving pictures to user messages."""
    middleware: list[Any] = []
    if select_messages is not None:

        def visible_request(request: Any) -> Any:
            return request.override(messages=select_messages(list(request.messages)))

        middleware.append(_PatchModelCall(visible_request, reads_files=True))
    if trigger_tokens is None:
        return middleware
    found = (get_tool_metadata(cast(Callable[..., Any], t)).standing_note for t in tools)
    notes = list(dict.fromkeys(note for note in found if note))
    return [
        *middleware,
        _CompactMiddleware(model, trigger_tokens, open_tasks, notes, select_messages),
        clear_old_tool_results_middleware(trigger_tokens // 2, notes),
    ]


def _edit_guard(
    resolve_file: Callable[[str], Path],
    tools: Sequence[Callable[..., Any] | BaseTool],
    on_write: Callable[[Path, bool], None] | None = None,
    on_move: Callable[[Path, Path], None] | None = None,
) -> EditGuardMiddleware:
    writes, scripts = _writer_names(tools), _writer_names(tools, "EXEC")
    reader = next((t for t in tools if tool_name(t) == "Read"), None)
    lookup = (
        get_tool_metadata(cast(Callable[..., Any], reader)).observed_revision if reader else None
    )
    keep = {
        tool_name(tool): callback
        for tool in tools
        if (callback := get_tool_metadata(cast(Callable[..., Any], tool)).keep_conflict)
    }
    return EditGuardMiddleware(resolve_file, writes, scripts, on_write, on_move, lookup, keep)


def _dispatch(
    tools: Sequence[Callable[..., Any] | BaseTool],
    state: Path | None,
    redact: Callable[[str], str] | None,
) -> list[Any]:
    # Ordered calls must release their successor even on a receipt hit. Only store
    # the redacted tool result, after the approval gate and outside the edit guard.
    middleware: list[Any] = [CallOrderMiddleware()]
    if state is not None or redact is not None:
        effects = {
            tool_name(t): meta
            for t in tools
            if (meta := get_tool_metadata(cast(Callable[..., Any], t))).risk_category != "READ"
        }
        receipts = RecordedEffects(state, effects) if state is not None and effects else None
        middleware.append(_RedactToolResultsMiddleware(redact or (lambda s: s), receipts))
    middleware.append(_CatchToolErrorsMiddleware(repeat_note(tools), call_refusal(tools)))
    return middleware


def build_langgraph_agent(
    model: Any,
    tools: Sequence[Callable[..., Any] | BaseTool],
    instructions: str,
    *,
    checkpointer: Any = None,
    effect_state: Path | None = None,
    extra_interrupt_tool_names: Iterable[str] = (),
    question_tool_names: Iterable[str] = (),
    max_turns: int | None = None,
    max_tokens: tuple[int, str] | None = None,
    auto_compact_tokens: int | None = None,
    defer_tools: bool = False,
    core_tool_names: Iterable[str] = (),
    take_steers: Callable[[], Awaitable[list[tuple[str, list[str], str]]]] | None = None,
    redact: Callable[[str], str] | None = None,
    resolve_file: Callable[[str], Path] | None = None,
    open_tasks: Callable[[], str] | None = None,
    on_write: Callable[[Path, bool], None] | None = None,
    on_move: Callable[[Path, Path], None] | None = None,
    select_messages: Callable[[list[Any]], list[Any]] | None = None,
    request_notes: Callable[[Any], Any] | None = None,
    on_context: Callable[[Any, Any], Any] | None = None,
) -> Any:
    """Build a LangGraph agent reusing coscribe's own ToolMetadata.

    `model` is a LangChain chat model (see runtime_lg/providers.py). `tools`
    is usually the *same* list of plain functions build_coordinator_agent
    already assembles from tools/__init__.py's build_*_tools factories --
    passed straight through, no @tool wrapping needed (create_agent accepts
    plain callables directly). A `BaseTool` (e.g. runtime_lg/subagents.py's
    Agent, which needs @tool for InjectedToolCallId) works too --
    `.__name__` doesn't exist on those, so `.name` is tried first below.

    Approval gating: every tool whose existing ToolMetadata.requires_approval
    is True is added to a HumanInTheLoopMiddleware interrupt_on map --
    it reuses the *same* per-tool metadata rather than a parallel
    tagging system. A bare BaseTool with no coscribe
    ToolMetadata attached (Agent today) just gets the all-tools-
    auto-approved default, same as any other untagged callable.

    `extra_interrupt_tool_names`: additional tool names to route through
    that same interrupt point even though their own ToolMetadata doesn't
    require approval -- conversation/session.py passes every tool name here when
    PreToolUse hooks are configured, since a hook needs the chance to veto a
    low-risk tool too, not just the ones that would already stop for
    approval. The caller is
    responsible for auto-approving these once resumed if no hook denies
    them and the tool doesn't otherwise require human approval -- this
    function only arranges for the interrupt to fire, it doesn't decide
    what to do with it.

    `question_tool_names`: tool names that always interrupt with only
    `"respond"` as an allowed decision (`tools/bookkeeping/interaction.py`'s
    `AskUserQuestion`, today) -- unlike an approval-gated tool, which
    the human approves/rejects/edits and then the tool itself actually
    runs, a "respond"-only tool's own Python body never executes at all:
    the human's answer is substituted directly as the tool's result. See
    `HumanInTheLoopMiddleware._process_decision`'s own "Skip tool
    execution; the human answers on behalf of the tool" comment. The
    caller (`conversation/session.py`'s `_decide_action_request`) is responsible
    for only ever returning a `{"type": "respond", ...}` decision for a
    name in this set -- any other decision type raises inside the
    middleware, since `allowed_decisions=["respond"]` is the only one
    configured here.

    `auto_compact_tokens` is passed only by `conversation/session.py`'s
    top-level `ChatSessionLG._build_lg_agent`: sub-agents never compact, and
    their turn cap is their own, not `Settings.max_turns`.

    `max_turns`: caps the number of *model calls* per user turn (via
    `_TurnModelCallLimitMiddleware`, counted from the history so approvals
    don't reset it), ending the turn gracefully with an injected message
    instead of raising
    -- chosen over LangGraph's own `recursion_limit` config knob, which
    counts raw graph steps (not model calls) and raises `GraphRecursionError`
    instead of ending cleanly; see runtime_lg/README.md for the
    `recursion_limit = 2*max_turns + 1` formula this middleware replaced.

    `max_tokens`: (tokens, go-on message), see `token_limit.py` (decision 0043).

    `defer_tools`/`core_tool_names`: when `defer_tools` is True, every tool
    not named in `core_tool_names` is hidden from the model by default --
    a `ToolSearch` tool (see `tool_deferral.py`) is added so the model
    can discover and start calling any of them on demand. `tools` itself
    is unaffected either way (the full set is always given to
    `create_agent`, so `ToolNode` can execute anything once called --
    only what's *advertised* to the model per call changes); see
    `tool_deferral.py`'s own module docstring for why this is safe with
    approval gating and doesn't need `core_tool_names` to include
    anything already covered by `extra_interrupt_tool_names`/
    `question_tool_names` above. `core_tool_names` is ignored when
    `defer_tools` is False.

    `auto_compact_tokens`: when set, adds a `SummarizationMiddleware` using
    `trigger=("tokens", auto_compact_tokens)` rather than the middleware's
    own native `trigger=("fraction", X)` mode -- deliberately, not by
    oversight: `("fraction", X)` requires `model.profile["max_input_tokens"]`,
    which is empty (`{}`) for `ChatGoogleGenerativeAI` and any custom-
    `base_url` `ChatOpenAI` (i.e. Gemini and DeepSeek/GLM/NVIDIA-style
    custom providers -- confirmed live for all three), and
    `SummarizationMiddleware.__init__` raises immediately if a
    fraction-based trigger is requested without profile data. The caller
    computes `auto_compact_tokens` from this project's own already-working
    `LLMClient.get_context_window(model_string)` instead of depending on
    LangChain's incomplete model-profile registry -- see `conversation/session.py`'s
    `_build_lg_agent`. `open_tasks`: `_CompactMiddleware`, `turn_checks`; `context_editing` at half.
    """
    approval_tool_names = {
        tool_name(t)
        for t in tools
        # get_tool_metadata's own signature only names Callable, but it's
        # really just getattr(func, TOOL_METADATA_ATTR, ...) underneath --
        # genuinely safe on a BaseTool too, this cast isn't hiding a real
        # type mismatch, just widening for a helper runtime_lg reuses as-is.
        if get_tool_metadata(cast(Callable[..., Any], t)).requires_approval
    } | set(extra_interrupt_tool_names)
    question_tool_names_set = set(question_tool_names)
    middleware = _dispatch(tools, effect_state, redact)
    if resolve_file is not None:
        middleware.append(_edit_guard(resolve_file, tools, on_write, on_move))
    # Only for an Anthropic model: importing langchain_anthropic pulls in the
    # whole anthropic SDK, ~0.6s of every server start for people who never
    # use it. A model switch rebuilds this graph (ChatSessionLG.switch_model),
    # so the check is re-made on each switch. The middleware also checks the
    # model itself; unsupported_model_behavior="ignore" because a non-Anthropic
    # model is never the middleware's concern here.
    #
    # Gemini/OpenAI-compatible models get their own automatic prefix caching
    # from a stable system prompt (see current_date_note's docstring in
    # messages.py); this middleware re-tags the last system-prompt block and
    # the last tool definition with cache_control on every model call, which
    # is what Anthropic needs on top. It does NOT place a breakpoint on the
    # growing message history -- see ROADMAP.md's Phase 0.
    if any(c.__module__.startswith("langchain_anthropic") for c in type(model).__mro__):
        from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware

        middleware.append(AnthropicPromptCachingMiddleware(unsupported_model_behavior="ignore"))
    if approval_tool_names or question_tool_names_set:
        interrupt_on: dict[str, Any] = dict.fromkeys(approval_tool_names, True)
        interrupt_on.update(
            dict.fromkeys(question_tool_names_set, {"allowed_decisions": ["respond"]})
        )
        middleware.append(_ApprovalMiddleware(call_refusal(tools), interrupt_on=interrupt_on))
    if take_steers is not None:
        middleware.append(_SteerMiddleware(take_steers))
    if max_turns is not None:
        middleware.append(_TurnModelCallLimitMiddleware(max_turns))
    if max_tokens is not None:
        middleware.append(TokenLimitMiddleware(*max_tokens))
    middleware += _model_context(model, auto_compact_tokens, open_tasks, tools, select_messages)

    middleware += turn_end(open_tasks, tools, resolve_file, redact)
    middleware += [_PatchModelCall(_every_call_answered), _old_tool_ids()]

    final_tools = list(tools)
    if defer_tools:
        core_names = set(core_tool_names)
        deferred = [t for t in tools if tool_name(t) not in core_names]
        # Appended to the *full* tools list passed to create_agent (ToolNode must recognize a
        # deferred tool when the model runs it); DeferredToolMiddleware's wrap_model_call, inside
        # every middleware but the DSML repair, narrows what a request advertises and rewrites
        # UseTool calls before the approval middleware reads them.
        final_tools.append(build_search_tools_tool(deferred))
        final_tools.append(build_use_tool_tool())
        middleware.append(DeferredToolMiddleware(core_names))
    if request_notes is not None:
        middleware.append(_PatchModelCall(request_notes, reads_files=True))
    if on_context is not None:
        middleware.append(_PatchModelCall(response=on_context))
    middleware.append(_PatchModelCall(without_reply_times, _completed_response))

    return create_agent(
        model,
        final_tools,
        system_prompt=instructions,
        middleware=middleware,
        checkpointer=checkpointer or InMemorySaver(),
    )
