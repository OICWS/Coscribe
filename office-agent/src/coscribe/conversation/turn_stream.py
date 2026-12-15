"""One model-and-tools run (`astream`) forwarded to the tab as it happens: the model's narration,
each tool's start and result, and the running token count."""

from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, TypeVar, cast

from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_core.messages.ai import UsageMetadata
from langgraph.types import Command

from ..runtime_lg import extract_text as _extract_text
from ..runtime_lg import tool_result_value as _tool_result_value
from ..runtime_lg import unwrap_use_tool_call
from ..tool_titles import current_tool_name
from ..tools import QUESTION_TOOL_NAMES, TASK_DRAFT_TOOL_NAMES, WorkspaceScope
from .doc_drafts import DocDrafts
from .events import EventSink
from .history import close_orphaned_tool_calls
from .stopped_turn import keep_stopped_turn
from .turn_record import TurnRecorder, observed
from .turn_text import format_reply, usage_event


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
    spoke, last_id = False, None
    async for mode, chunk in _without_summaries(stream):
        message = chunk[0] if mode == "messages" else None
        if isinstance(message, ToolMessage):
            spoke = False
        elif isinstance(message, AIMessage) and _extract_text(message.content):
            if spoke and message.id != last_id:
                yield mode, (AIMessageChunk(content="\n\n", id=message.id), chunk[1])
            spoke, last_id = True, message.id
        yield mode, chunk


class TurnStreamHost(Protocol):
    """What the stream reads and writes on the session it belongs to."""

    config: dict[str, Any]
    lg_agent: Any
    thread_id: str
    settings: Any
    _turn_websocket: Any
    plan_mode: bool
    _stop_requested: bool
    _gated_tool_risks: dict[str, str]
    # Per tool name: (call id, arguments) of each call whose result hasn't come back yet.
    _pending_tool_args: dict[str, list[tuple[str, dict[str, Any]]]]
    _last_usage_metadata: UsageMetadata | None

    def workspace_scope(self) -> WorkspaceScope: ...

    async def _run_post_tool_use_hooks(
        self, name: str, args: dict[str, Any], result: Any
    ) -> None: ...

    async def _send_tool_started(
        self, name: str, args: dict[str, Any], websocket: EventSink
    ) -> None: ...


class TurnStreamer:
    def __init__(self, host: TurnStreamHost) -> None:
        self._host = host
        # The reply text of the model call in flight, which a hard stop keeps.
        self.streamed: list[str] = []
        # Off once the conversation is being deleted, which a kept turn would bring back.
        self.keep_stopped_work = True
        # Set for the turn that is running (`recorded_turn`); None counts nothing.
        self.record: TurnRecorder | None = None
        self.doc_drafts: DocDrafts | None = None
        # The turn ended at the result of a tool that ends it (an emoji on the user's message),
        # which runtime_lg's turn_checks marks "ends_turn" in the result's response_metadata.
        self.ended_at_tool = False

    def reply(self, text: str) -> str:
        """The finished turn's reply as the page shows it. A turn a tool ended has said what it
        had to; no words then is not a model that went quiet."""
        return "" if self.ended_at_tool and not text.strip() else format_reply(text)

    async def stopped(self, text: str | None = None) -> str:
        """What the page shows for a turn that ended on a stop, after keeping its work in the
        history. `text` is the finished reply; a hard stop passes none and keeps what streamed."""
        said = "".join(self.streamed) if text is None else text
        return await keep_stopped_turn(self._host, said, keep=self.keep_stopped_work)

    async def _turn_events(self, source: Any, drafts: DocDrafts) -> Any:
        pending: AIMessageChunk | None = None
        try:
            async for mode, chunk in _shown(observed(source, self.record)):
                if mode == "updates" and pending is not None and not self._host.plan_mode:
                    # The model's message is complete before any of its tools run or wait.
                    await drafts.update(pending, self._host.workspace_scope, force=True)
                if mode == "messages":
                    message = chunk[0]
                    if isinstance(message, AIMessageChunk) and message.tool_call_chunks:
                        pending = message if pending is None else pending + message
                        if not self._host.plan_mode:
                            await drafts.update(pending, self._host.workspace_scope)
                    elif isinstance(message, ToolMessage):
                        pending = None
                        await drafts.finish(message.tool_call_id, message.status != "error")
                yield mode, chunk
        finally:
            await source.aclose()
            if self.doc_drafts is None:
                await drafts.close()

    async def stream_turn(self, turn_input: Any, websocket: EventSink) -> str:
        """Run one `astream()` call and return only the last model response's narration.

        A call can cover several model responses when an ungated tool runs in between. Each
        response's narration already streamed live as its own bubble, so the return value
        restarts at every tool result: joining them would glue the pre-tool text onto the
        post-tool text with no separator. A gated call ends the call at the interrupt with
        no tool result, so there the return value is already one segment.

        A tool result carries no arguments, so each call's arguments are recovered from the
        streamed model chunks and parked in `_pending_tool_args` until its result arrives,
        in this call or, for a gated call, in the one resumed after approval.

        Stop is cooperative, checked after every chunk: it cannot cut a model call in flight.
        The generator is closed so an abandoned one does not run on in the background.
        """
        host = self._host
        agent, config = host.lg_agent, host.config
        host._turn_websocket = websocket
        self.ended_at_tool = False
        if not isinstance(turn_input, Command):
            await close_orphaned_tool_calls(agent, config)
        self.streamed = text_parts = []
        accumulated: AIMessageChunk | None = None
        # The chunks of the latest model response only. Each response's usage already counts
        # the whole prompt it was sent, so summing responses would count the context twice.
        segment: AIMessageChunk | None = None
        registered_ids: set[str] = set()

        def _flush_accumulated() -> None:
            nonlocal accumulated
            if accumulated is None:
                return
            for call in accumulated.tool_calls:
                call_id = call["id"]
                if call_id is not None and call_id not in registered_ids:
                    # The stream carries the model's own UseTool call, and a call by an old
                    # id (decision 0063); the tool's result comes back under the current name.
                    name, args = unwrap_use_tool_call(call["name"], call["args"])
                    host._pending_tool_args[current_tool_name(name)].append((call_id, args))
                    registered_ids.add(call_id)
            # Providers number each response's tool calls from index 0 and send a call's
            # later argument pieces without its id, so adding chunks joins such a piece to
            # the first call with that index. Carried into the next response, its pieces
            # would join this response's call and the new call would lose its arguments.
            accumulated = None

        async def _capture_segment_usage() -> None:
            nonlocal segment
            if segment is not None and segment.usage_metadata:
                host._last_usage_metadata = segment.usage_metadata
                # Sent at every boundary, not only at turn end, so the token counter moves
                # during a long multi-tool turn.
                await websocket.send_json(usage_event(segment.usage_metadata))
            segment = None

        # "updates" is only for the model node's finished message: it lands before any of
        # its tool calls run, which "messages" has no event for.
        source = agent.astream(turn_input, config=config, stream_mode=["messages", "updates"])
        stream = self._turn_events(source, self.doc_drafts or DocDrafts(websocket))
        try:
            async for mode, chunk in stream:
                if mode == "updates":
                    await self.announce_started_tools(chunk, websocket)
                    continue
                message, _metadata = chunk
                self.ended_at_tool = bool(message.response_metadata.get("ends_turn"))
                if isinstance(message, AIMessageChunk):
                    text = _extract_text(message.content)
                    if text:
                        text_parts.append(text)
                        await websocket.send_json({"type": "agent_delta", "text": text})
                    accumulated = message if accumulated is None else accumulated + message
                    segment = message if segment is None else segment + message
                elif isinstance(message, ToolMessage):
                    _flush_accumulated()
                    await _capture_segment_usage()
                    text_parts.clear()
                    name = message.name or ""
                    result_value = _tool_result_value(message.content)
                    args = _take_args(host._pending_tool_args[name], message.tool_call_id)
                    await host._run_post_tool_use_hooks(name, args, result_value)
                    # A question or draft tool already has its own card; a tool_result too
                    # would add a second row for the same interaction.
                    if name not in QUESTION_TOOL_NAMES and name not in TASK_DRAFT_TOOL_NAMES:
                        # The arguments ride along so a live row can show the real filename
                        # or query; nothing else carries them for an ungated tool.
                        await websocket.send_json(
                            {
                                "type": "tool_result",
                                "tool_name": name,
                                "arguments": args,
                                "result": result_value,
                                "is_error": message.status == "error",
                            }
                        )
                elif isinstance(message, AIMessage):
                    # A message a middleware added without a model call (the turn cap's
                    # closing message) arrives whole, not as chunks, and is a plain
                    # AIMessage; dropping it would end the turn without saying why.
                    text = _extract_text(message.content)
                    if text:
                        text_parts.append(text)
                        await websocket.send_json({"type": "agent_delta", "text": text})
                if host._stop_requested:
                    break
        finally:
            await stream.aclose()
        _flush_accumulated()
        await _capture_segment_usage()
        return "".join(text_parts)

    async def announce_started_tools(self, update: Any, websocket: EventSink) -> None:
        """Tell the page which ungated calls are about to run. Gated ones are announced by
        the approval path instead, and only when nobody is asked: a call waiting for
        approval shows as its approval card."""
        if not isinstance(update, dict):
            return
        # Only the model node adds new calls: the compaction's update re-adds the kept tail,
        # whose calls ran before it.
        for node, node_update in update.items():
            automatic = node == "_CompactMiddleware.before_model"
            if automatic and isinstance(node_update, dict):
                for message in (node_update.get("messages", []) or [])[1:2]:
                    info = getattr(message, "additional_kwargs", {}).get("coscribe_compaction")
                    if info:
                        await websocket.send_json(
                            {
                                "type": "compacted",
                                "before": info["before"],
                                "after": info["after"],
                                "elapsed_ms": 0,
                                "tokens_saved": info["tokens_saved"],
                                "automatic": True,
                                "retained_user_turns": info["retained_user_turns"],
                            }
                        )
            if node != "model" or not isinstance(node_update, dict):
                continue
            for message in node_update.get("messages", []) or []:
                if not isinstance(message, AIMessage):
                    continue
                for call in message.tool_calls:
                    if call["name"] not in self._host._gated_tool_risks:
                        await self._host._send_tool_started(call["name"], call["args"], websocket)


def _take_args(pending: list[tuple[str, dict[str, Any]]], call_id: str) -> dict[str, Any]:
    """The arguments of the call a result answers. Calls made together finish in any order, so
    matching by name alone gave one call's result another's arguments; the oldest call of that
    name is the fallback for a result whose id the stream didn't carry."""
    for index, (pending_id, _args) in enumerate(pending):
        if pending_id == call_id:
            return pending.pop(index)[1]
    return pending.pop(0)[1] if pending else {}


_Turn = TypeVar("_Turn", bound=Callable[..., Awaitable[None]])


def recorded_turn(run: _Turn) -> _Turn:
    """Wrap the session method that runs one turn so the turn leaves its line, however it ends."""

    @functools.wraps(run)
    async def wrapper(
        session: Any, text: str, websocket: EventSink, *args: Any, **kwargs: Any
    ) -> None:
        mode = session.permission_mode.replace("-", "_")
        recorder = session._turn_streamer.record = TurnRecorder(
            session.settings.state_dir,
            thread_id=session.thread_id,
            kind="conversation",
            model=session._model_string,
            effort=session._effort,
            mode=mode,
            # A sub-agent's or a background task's report runs as a turn nobody typed.
            notice=bool(kwargs.get("notice", False)),
        )
        drafts = session._turn_streamer.doc_drafts = DocDrafts(websocket)
        try:
            with WorkspaceScope.track_extra_folders(session.extra_folders):
                await run(session, text, websocket, *args, **kwargs)
        except Exception as error:
            recorder.failed(error)
            raise
        finally:
            recorder.finish(stopped=session._stop_requested)
            session._turn_streamer.doc_drafts = None
            await drafts.close()

    return cast(_Turn, wrapper)
