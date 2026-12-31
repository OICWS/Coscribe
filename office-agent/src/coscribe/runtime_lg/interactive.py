"""The interactive runner. Bind limits once per model, then stream one pass per
input or answer. The conversation owns policy, hooks, draft previews and display."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.messages.ai import UsageMetadata as UsageMetadata
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.runnables.config import merge_configs
from langgraph.constants import TAG_NOSTREAM
from langgraph.graph import END
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.prebuilt import InjectedState
from langgraph.types import Command

from ..workflows import AgentCall
from .agent_stream import RunRecord
from .connector_results import identity, visible_result
from .conversation_source import CheckpointConversations, Transcript
from .effects import ToolResultUncertain as ToolResultUncertain
from .messages import extract_images as extract_images
from .messages import extract_text, summary_text, tool_result_value
from .messages import viewer_note as viewer_note
from .model_recovery import ModelAttempt
from .model_recovery import ModelReplyIncomplete as ModelReplyIncomplete
from .model_recovery import ModelReplyInterrupted as ModelReplyInterrupted
from .tool_calls import answer_every_tool_call, stopped_turn_messages
from .tool_deferral import unwrap_use_tool_call


@dataclass(frozen=True)
class ChatPlan:
    instructions: str
    max_steps: int | None
    compact_tokens: int
    version: int = 1

    def bind(self, build: Callable[..., Any], model: Any, tools: Any, **options: Any) -> Any:
        return build(
            model,
            tools,
            self.instructions,
            max_turns=self.max_steps,
            auto_compact_tokens=self.compact_tokens,
            **options,
        )


@dataclass(frozen=True)
class ChatInput:
    content: str | list[str | dict[Any, Any]]
    notice: bool
    root: Path
    sent_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    open_file: Mapping[str, Any] | None = None
    memory: tuple[tuple[str, int, str], ...] = ()
    memory_scope: tuple[str, int] | None = None

    @cached_property
    def message(self) -> HumanMessage:
        """Keep the generated identity through a retry and the originating tab's receipt."""
        return HumanMessage(
            self.content,
            additional_kwargs={"notice": self.notice, "sent_at": self.sent_at},
            response_metadata={
                "coscribe_root": str(self.root.resolve()),
                **({"coscribe_memory": self.memory} if self.memory else {}),
                **({"coscribe_memory_scope": self.memory_scope} if self.memory_scope else {}),
                **({"coscribe_open_file": self.open_file} if self.open_file else {}),
            },
        )


@dataclass(frozen=True)
class ChatAnswer:
    decisions: dict[str, Any]


@dataclass(frozen=True)
class ChatPause:
    key: str
    requests: list[dict[str, Any]]


async def chat_pauses(agent: Any, config: dict[str, Any]) -> list[ChatPause] | None:
    state = await agent.aget_state(config)
    if not state.next:
        return None
    return [
        ChatPause(i.id, i.value.get("action_requests", []))
        for task in state.tasks
        for i in task.interrupts
    ]


# The drafting tools need the live turn, including uncommitted calls. This
# annotation is consumed by the tool builder and stays out of provider schemas.
LiveTurn = Annotated[dict[str, Any], InjectedState]


def is_human(message: Any) -> bool:
    return isinstance(message, HumanMessage)


def is_result(message: Any) -> bool:
    return isinstance(message, ToolMessage)


def dialogue(instructions: str, turns: Sequence[Mapping[str, str]]) -> list[BaseMessage]:
    prompt: list[BaseMessage] = [SystemMessage(content=instructions)]
    for turn in turns:
        cls = HumanMessage if turn["role"] == "user" else AIMessage
        prompt.append(cls(content=turn["text"]))
    return prompt


async def side_reply(model: Any, prompt: list[BaseMessage]) -> str:
    """No tools, user-facing deltas or checkpoint writes for a background call."""
    reply = await model.ainvoke(prompt, config={"tags": [TAG_NOSTREAM]})
    return extract_text(reply.content)


async def side_text(model: Any, instructions: str, text: str) -> str:
    return await side_reply(
        model, [SystemMessage(content=instructions), HumanMessage(content=text)]
    )


chat_title = side_text


@dataclass(frozen=True)
class HistoryPage:
    transcript: Transcript
    paused: bool
    cursor: dict[str, Any] | None

    @classmethod
    def read(cls, state: Any) -> HistoryPage:
        return cls(
            CheckpointConversations.from_snapshot(state),
            bool(state.next),
            getattr(state, "config", None),
        )


async def history_page(agent: Any, config: dict[str, Any]) -> HistoryPage:
    return HistoryPage.read(await agent.aget_state(config))


async def committed_history(saver: Any, config: dict[str, Any]) -> HistoryPage | None:
    """An input in an unfinished graph update alone cannot authorize an edit."""
    saved = await saver.aget_tuple(config)
    if saved is None:
        return None
    messages = saved.checkpoint["channel_values"].get("messages", [])
    return HistoryPage(Transcript(messages), bool(saved.pending_writes), saved.config)


async def previous_page(
    agent: Any, config: dict[str, Any], before: dict[str, Any] | None
) -> HistoryPage | None:
    # Exhaust a single-page read to release the SQLite lock before the next one.
    pages = [
        HistoryPage.read(s) async for s in agent.aget_state_history(config, before=before, limit=1)
    ]
    return pages[0] if pages else None


async def summarize(model: Any, instructions: str, transcript: str) -> str:
    # A manual /compact historically uses the main model with its normal config.
    reply = await model.ainvoke(
        [SystemMessage(content=instructions), HumanMessage(content=transcript)]
    )
    return summary_text(extract_text(reply.content))


async def compact_history(
    agent: Any, config: dict[str, Any], messages: list[Any], note: str
) -> tuple[int, int]:
    saved = max(
        0,
        count_tokens_approximately(messages)
        - count_tokens_approximately([HumanMessage(content=note)]),
    )
    summary = HumanMessage(
        content=note,
        response_metadata=CheckpointConversations.summary_metadata(messages),
        additional_kwargs={
            "lc_source": "summarization",
            "coscribe_compaction": {"tokens_saved": saved},
        },
    )
    await agent.aupdate_state(
        config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), summary]}
    )
    after = await CheckpointConversations.current(agent, config)
    return saved, len(after.messages)


async def remove_history(
    agent: Any, config: dict[str, Any], messages: list[Any] | None = None
) -> None:
    """None clears the epoch. An explicit slice removes exactly its IDs."""
    removals = (
        [RemoveMessage(id=REMOVE_ALL_MESSAGES)]
        if messages is None
        else [RemoveMessage(id=m.id) for m in messages]
    )
    if removals:
        await agent.aupdate_state(config, {"messages": removals})


async def fork_history(agent: Any, thread_id: str, inherited: list[Any], marker: str) -> None:
    copied, _ = answer_every_tool_call(inherited)
    copied = [
        m.model_copy(update={"response_metadata": {**m.response_metadata, marker: True}})
        if isinstance(m, (HumanMessage, ToolMessage))
        else m
        for m in copied
    ]
    config = {"configurable": {"thread_id": thread_id}}
    await agent.aupdate_state(config, {"messages": copied}, as_node="tools")
    await agent.aupdate_state(config, None, as_node=END)


@dataclass(frozen=True)
class DraftCalls:
    tool_call_chunks: list[Any]


@dataclass(frozen=True)
class ChatAttempt:
    key: str
    reset: bool
    draft_ids: tuple[str, ...] = ()


class _AttemptSnapshot:
    def __init__(self) -> None:
        self.key: str | None = None
        self.segment: AIMessageChunk | None = None
        self.pending: DraftCalls | None = None
        self.ids: set[str] = set()

    def marker(
        self, marker: ModelAttempt, segment: AIMessageChunk | None, pending: DraftCalls | None
    ) -> tuple[ChatAttempt | None, AIMessageChunk | None, DraftCalls | None]:
        if not marker.reset:
            self.key = marker.key
            self.segment, self.pending = segment, pending
            self.ids.clear()
            return ChatAttempt(marker.key, False), segment, pending
        if marker.key != self.key:
            return None, segment, pending
        self.key = None
        return ChatAttempt(marker.key, True, tuple(sorted(self.ids))), self.segment, self.pending

    def chunks(self, chunks: list[Any]) -> None:
        self.ids.update(str(c["id"]) for c in chunks if c.get("id"))


@dataclass(frozen=True)
class ChatUpdate:
    calls: list[AgentCall]
    compacted: dict[str, Any] | None
    draft: DraftCalls | None


@dataclass(frozen=True)
class ChatResult:
    name: str
    call_id: str
    value: Any
    error: bool
    connector: dict[str, Any] | None = None

    @property
    def shown(self) -> Any:
        return visible_result(self.value, self.connector)


@dataclass(frozen=True)
class ChatDelta:
    text: str
    ends_turn: bool
    result: ChatResult | None = None
    draft: DraftCalls | None = None
    attempt_id: str | None = None


def _update(chunk: Any, draft: DraftCalls | None, risks: dict[str, str]) -> ChatUpdate:
    calls = []
    compacted = None
    if isinstance(chunk, dict):
        for node, data in chunk.items():
            if not isinstance(data, dict):
                continue
            messages = data.get("messages") or []
            automatic = node == "_CompactMiddleware.before_model"
            if automatic:
                for message in messages[1:2]:
                    compacted = getattr(message, "additional_kwargs", {}).get("coscribe_compaction")
            # The compacted tail replays old calls. Only model updates propose new ones.
            if node == "model":
                for message in messages:
                    if isinstance(message, AIMessage):
                        for call in message.tool_calls:
                            name = call["name"]
                            calls.append(
                                AgentCall(
                                    call["id"] or "", name, call["args"], risks.get(name, "unknown")
                                )
                            )
    return ChatUpdate(calls, compacted, draft)


class _ModelStarts(AsyncCallbackHandler):
    """Stop can cancel a request before any message or model update appears."""

    def __init__(self, record: RunRecord, thread_id: str | None) -> None:
        self.record = record
        self.thread_id = thread_id
        self.seen: set[UUID] = set()

    async def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        metadata: dict[str, Any] | None = None,
        tags: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        del serialized, messages
        # Callbacks propagate to tools and their child graphs, which own separate records.
        if (
            metadata
            and metadata.get("langgraph_node") == "model"
            and metadata.get("thread_id") == self.thread_id
            and TAG_NOSTREAM not in (tags or ())
            and run_id not in self.seen
        ):
            self.seen.add(run_id)
            self.record.count(MODEL_START, run_id)


MODEL_START = _ModelStarts.on_chat_model_start.__name__


class ChatPass:
    """One stream up to a pause, Stop or completion. Flush the last segment even
    on cooperative Stop. Resumed passes answer the checkpoint's interrupt IDs."""

    def __init__(
        self,
        agent: Any,
        config: dict[str, Any],
        risks: dict[str, str],
        request: ChatInput | ChatAnswer,
        attempt: UUID,
    ) -> None:
        self.agent = agent
        self.config = config
        self.risks = risks
        self.request = request
        self.attempt = attempt
        self.segment: AIMessageChunk | None = None
        self.seen: set[str] = set()
        self.resolved: dict[str, AgentCall] = {}

    def finish_segment(self) -> tuple[list[AgentCall], UsageMetadata | None]:
        segment, self.segment = self.segment, None
        if segment is None:
            return [], None
        calls = []
        for call in segment.tool_calls:
            key = call["id"]
            if key is not None and key not in self.seen:
                name, args = unwrap_use_tool_call(call["name"], call["args"])
                calls.append(
                    self.resolved.get(key)
                    or AgentCall(key, name, args, self.risks.get(name, "unknown"))
                )
                self.seen.add(key)
        return calls, segment.usage_metadata

    async def events(
        self, record: RunRecord | None
    ) -> AsyncGenerator[ChatUpdate | ChatDelta | ChatAttempt]:
        request = self.request
        if isinstance(request, ChatInput):
            await close_orphaned_tool_calls(self.agent, self.config)
            data: Any = {"messages": [request.message]}
        else:
            data = Command(resume=request.decisions)
        config = {"run_id": self.attempt, **self.config}
        if record is not None:
            starts = _ModelStarts(record, self.config.get("configurable", {}).get("thread_id"))
            config["callbacks"] = merge_configs(
                {"callbacks": config.get("callbacks")}, {"callbacks": [starts]}
            )["callbacks"]
        source = self.agent.astream(
            data,
            config=config,
            stream_mode=["messages", "updates", "custom"],
            # A checkpoint refused on low disk space must stop the run before the next step's
            # tools act; written in the background, the step runs and its results are lost.
            durability="sync",
        )
        pending: DraftCalls | None = None
        attempt = _AttemptSnapshot()
        try:
            async for mode, chunk in _shown(observed(source, record)):
                if mode == "custom":
                    if isinstance(chunk, ModelAttempt):
                        event, self.segment, pending = attempt.marker(chunk, self.segment, pending)
                        if event is not None:
                            yield event
                    continue
                if mode == "updates":
                    update = _update(chunk, pending, self.risks)
                    # Streamed chunks still have the model's reference. Use what approval saw.
                    self.resolved.update((call.call_id, call) for call in update.calls)
                    yield update
                    if isinstance(chunk, dict) and "model" in chunk:
                        attempt.key = None
                    continue
                part = chunk[0]
                ends = bool(part.response_metadata.get("ends_turn"))
                if isinstance(part, ToolMessage):
                    pending = None
                    yield ChatDelta(
                        "",
                        ends,
                        ChatResult(
                            part.name or "",
                            part.tool_call_id,
                            tool_result_value(part.content),
                            part.status == "error",
                            identity(part),
                        ),
                    )
                    continue
                draft = None
                if isinstance(part, AIMessageChunk) and (
                    part.tool_call_chunks or part.usage_metadata
                ):
                    # A plan check can put two replies in one segment. Only tool arguments
                    # and usage combine across chunks. IDs and timestamps belong to each reply.
                    delta = AIMessageChunk(
                        content="",
                        tool_call_chunks=part.tool_call_chunks,
                        usage_metadata=part.usage_metadata,
                    )
                    self.segment = delta if self.segment is None else self.segment + delta
                    if part.tool_call_chunks:
                        attempt.chunks(part.tool_call_chunks)
                        pending = draft = DraftCalls(self.segment.tool_call_chunks)
                yield ChatDelta(
                    extract_text(part.content) if isinstance(part, AIMessage) else "",
                    ends,
                    draft=draft,
                    attempt_id=attempt.key,
                )
        finally:
            await source.aclose()


async def _without_summaries(stream: Any) -> Any:
    """The run's events without the automatic compaction's own model call: its summary goes
    into the history, not to the person as a reply."""
    async for mode, chunk in stream:
        if mode == "messages" and chunk[1].get("lc_source") == "summarization":
            continue
        yield mode, chunk


async def _shown(stream: Any) -> Any:
    """`_without_summaries`, with a paragraph break between two replies that no tool call
    separates (the model going on after the plan check), so they don't run together."""
    spoke = False
    last_id: str | None = None
    prior: tuple[bool, str | None] = (spoke, last_id)
    active: str | None = None
    async for mode, chunk in _without_summaries(stream):
        if mode == "custom" and isinstance(chunk, ModelAttempt):
            if not chunk.reset:
                active, prior = chunk.key, (spoke, last_id)
            elif active == chunk.key:
                spoke, last_id = prior
                active = None
            yield mode, chunk
            continue
        message = chunk[0] if mode == "messages" else None
        if isinstance(message, ToolMessage):
            spoke = False
        elif isinstance(message, AIMessage) and extract_text(message.content):
            if spoke and message.id != last_id:
                yield mode, (AIMessageChunk(content="\n\n", id=message.id), chunk[1])
            spoke, last_id = True, message.id
        yield mode, chunk


async def close_orphaned_tool_calls(agent: Any, config: dict[str, Any]) -> bool:
    """Give every tool call that never got a ToolMessage (a turn cancelled
    mid-tool: Stop, a dropped socket, a killed process) a placeholder one,
    and end the graph there. Every OpenAI-compatible provider rejects the
    whole history with a 400 otherwise, and a leftover pending "tools"
    node would re-run the cancelled call on the next resume.

    Skipped while an approval/question interrupt is pending: that tool
    call is legitimately unanswered and gets resumed, not patched.
    Rewrites the whole message list rather than appending, since a thread
    already corrupted by this bug has a newer HumanMessage after the
    orphan and the placeholder has to sit directly after its AIMessage.

    Also runs when leftover tasks exist but nothing needs a placeholder:
    aget_state folds in the pending writes of a tool that finished inside
    a superstep that never committed, but a fresh input restarts from the
    last *committed* checkpoint and drops those writes -- so the model
    would still see the orphan unless they're committed here."""
    state = await agent.aget_state(config)
    if not state.values or any(task.interrupts for task in state.tasks):
        return False
    messages = CheckpointConversations.from_snapshot(state).messages
    rebuilt, patched = answer_every_tool_call(messages)
    if not patched and not state.tasks:
        return False
    await agent.aupdate_state(
        config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *rebuilt]}, as_node="tools"
    )
    await agent.aupdate_state(config, None, as_node=END)
    return True


async def save_stopped_chat(
    agent: Any, config: dict[str, Any], text: str, running: list[str]
) -> None:
    await close_orphaned_tool_calls(agent, config)
    state = await agent.aget_state(config)
    if not state.values or any(task.interrupts for task in state.tasks):
        return
    added = stopped_turn_messages(list(state.values.get("messages", [])), text, running)
    await agent.aupdate_state(config, {"messages": added}, as_node="tools")
    await agent.aupdate_state(config, None, as_node=END)


async def observed(stream: Any, recorder: RunRecord | None) -> AsyncIterator[Any]:
    """A run's events, unchanged, counted into `recorder` as they pass."""
    try:
        async for mode, chunk in stream:
            if recorder is not None and (
                mode != "custom" or isinstance(chunk, ModelAttempt) and chunk.reset
            ):
                recorder.count(mode, chunk)
            yield mode, chunk
    except (Exception, asyncio.CancelledError) as error:
        if recorder is not None:
            recorder.failed(error)
        raise


def count_event(recorder: Any, mode: str, chunk: Any) -> None:
    """Count one event of a run, including the reset of an interrupted model attempt."""
    if mode == "custom":
        if isinstance(chunk, ModelAttempt) and chunk.reset:
            recorder.discard_model_call()
        return
    if mode == "updates":
        # Non-streaming models may supply usage only on the finished message.
        update = chunk.get("model") if isinstance(chunk, dict) else None
        messages = update.get("messages") if isinstance(update, dict) else None
        for message in messages or []:
            if isinstance(message, AIMessage):
                recorder.model_call(message.usage_metadata)
        return
    message = chunk[0]
    if isinstance(message, AIMessageChunk) and chunk[1].get("langgraph_node", "model") == "model":
        recorder.usage(message.usage_metadata)
    elif isinstance(message, ToolMessage):
        recorder.tool(
            message.name or "", is_error=message.status == "error", result=message.content
        )
