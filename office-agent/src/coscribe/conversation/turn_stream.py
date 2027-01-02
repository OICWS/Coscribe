"""One model-and-tools run (`astream`) forwarded to the tab as it happens: the model's narration,
each tool's start and result, and the running token count."""

from __future__ import annotations

import asyncio
import contextlib
import functools
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol, TypeVar, cast
from uuid import uuid4

from .. import file_history
from ..runtime_lg import chat_turn
from ..tool_titles import current_tool_name
from ..tools import QUESTION_TOOL_NAMES, TASK_DRAFT_TOOL_NAMES, WorkspaceScope
from .doc_drafts import DocDrafts
from .events import EventSink, SendReceipts, TurnSocket
from .stopped_turn import keep_stopped_turn
from .turn_record import TurnRecorder
from .turn_text import failed_turn_event, format_reply, usage_event
from .wire import AgentDeltaEvent


class TurnStreamHost(Protocol):
    """What the stream reads and writes on the session it belongs to."""

    config: dict[str, Any]
    lg_agent: Any
    thread_id: str
    settings: Any
    _turn_websocket: Any
    _live_websocket: Any
    send_receipts: SendReceipts
    plan_mode: bool
    _stop_requested: bool
    _gated_tool_risks: dict[str, str]
    # Per tool name: (call id, arguments) of each call whose result hasn't come back yet.
    _pending_tool_args: dict[str, list[tuple[str, dict[str, Any]]]]
    _last_usage_metadata: chat_turn.UsageMetadata | None

    def reset_context_usage(self, tokens_saved: int | None = None) -> None: ...

    async def _run_model_turn(
        self, text: str, websocket: EventSink, turn_input: chat_turn.ChatInput, saved: Any
    ) -> None: ...

    def workspace_scope(self) -> WorkspaceScope: ...

    async def _run_post_tool_use_hooks(
        self, name: str, args: dict[str, Any], result: Any
    ) -> None: ...

    async def _send_tool_started(
        self, name: str, args: dict[str, Any], websocket: EventSink
    ) -> None: ...


def _timing_scope(host: TurnStreamHost) -> WorkspaceScope | None:
    # Reopening the workspace can fail even if the turn log is still writable.
    try:
        return host.workspace_scope()
    except (OSError, ValueError, RuntimeError):
        return None


class _AttemptPresentation:
    def __init__(self) -> None:
        self.key: str | None = None
        self.prefix = 0

    async def receive(
        self, event: chat_turn.ChatAttempt, text: list[str], drafts: DocDrafts, socket: EventSink
    ) -> None:
        if not event.reset:
            self.key, self.prefix = event.key, len(text)
            return
        if event.key != self.key:
            return
        had_text = len(text) > self.prefix
        del text[self.prefix :]
        self.key = None
        for call_id in event.draft_ids:
            await drafts.finish(call_id)
        if had_text:
            await socket.send_json(
                AgentDeltaEvent(type="agent_delta", text="", attempt_id=event.key, reset=True)
            )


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

    def wrote(self, path: Path) -> None:
        if self.record:
            self.record.wrote(path)

    def moved(self, source: Path, destination: Path) -> None:
        if self.record:
            self.record.moved(source, destination)

    def reply(self, text: str) -> str:
        """The finished turn's reply as the page shows it. A turn a tool ended has said what it
        had to; no words then is not a model that went quiet."""
        if self.record and text.strip():
            self.record.reply()
        return "" if self.ended_at_tool and not text.strip() else format_reply(text)

    async def publish_failure(
        self,
        socket: EventSink,
        message_id: str | None,
        error: BaseException,
        confirm: Callable[[], Awaitable[None]],
    ) -> None:
        await confirm()
        host = self._host
        if (
            isinstance(socket, TurnSocket)
            and host._live_websocket is None
            and not host._stop_requested
        ):
            host.send_receipts.note_offline_failure(message_id)
        with contextlib.suppress(Exception):  # The tab may have closed mid-turn.
            await socket.send_json(failed_turn_event(error))

    async def publish_final(
        self, socket: EventSink, shown: str, confirm: Callable[[], Awaitable[None]]
    ) -> None:
        """The joining tab gets a canonical replay, not a rival terminal reply."""
        host = self._host
        displaced = (
            isinstance(socket, TurnSocket)
            and socket.reconcile_on_rejoin
            and host._live_websocket is not socket.origin
        )
        if not displaced:
            await socket.send_json({"type": "agent_message", "text": shown})
        await confirm()
        # Do not invent usage for a provider which did not supply it.
        if host._last_usage_metadata is not None:
            await socket.send_json(usage_event(host._last_usage_metadata))
        if not displaced:
            await socket.send_json({"type": "tasks_changed"})

    async def stopped(self, text: str | None = None) -> str:
        """What the page shows for a turn that ended on a stop, after keeping its work in the
        history. `text` is the finished reply; a hard stop passes none and keeps what streamed."""
        said = "".join(self.streamed) if text is None else text
        return await keep_stopped_turn(self._host, said, keep=self.keep_stopped_work)

    async def send_cancelled(self, websocket: EventSink, *, before_stream: bool) -> None:
        # Until streaming starts the buffer and checkpoint belong to the preceding turn.
        # Report any independent work, but never replay or rewrite that earlier reply.
        with contextlib.suppress(Exception):  # the client may already be gone
            shown = (
                await keep_stopped_turn(self._host, "", keep=False)
                if before_stream
                else await self.stopped()
            )
            await websocket.send_json({"type": "agent_message", "text": shown})
            await websocket.send_json({"type": "tasks_changed"})

    async def _show_update(self, event: chat_turn.ChatUpdate, websocket: EventSink) -> None:
        host = self._host
        if info := event.compacted:
            host.reset_context_usage(info["tokens_saved"])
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
            if host._last_usage_metadata is not None:
                await websocket.send_json(usage_event(host._last_usage_metadata))
        for call in event.calls:
            if call.tool not in host._gated_tool_risks:
                await host._send_tool_started(call.tool, call.args, websocket)

    @contextlib.asynccontextmanager
    async def _request(self, owner: file_history.FileRequest) -> AsyncIterator[None]:
        host = self._host
        with owner.bind():
            file_history.retain(owner)
            try:
                yield
            finally:
                # Release before reporting completion to the tab. A missing checkpoint
                # must keep earlier bytes protected and leave the turn outcome intact.
                if file_history.exists(owner.state):
                    paused = True
                    try:
                        with contextlib.suppress(Exception):
                            paused = bool(await chat_turn.chat_pauses(host.lg_agent, host.config))
                    finally:
                        await asyncio.to_thread(file_history.release, owner, paused)
                else:
                    file_history.release(owner)

    async def run_request(
        self,
        text: str,
        socket: EventSink,
        turn: chat_turn.ChatInput,
        saved: Any,
    ) -> None:
        # A client send ID may be reused after rewind. Mint one identity for all retries.
        key = uuid4().hex
        turn.message.id = key
        host = self._host
        owner = file_history.FileRequest(host.settings.state_dir, host.thread_id, key, fresh=True)
        with owner.bind():
            await self._host._run_model_turn(text, socket, turn, saved)

    async def resume_or_stream(
        self, turn_input: chat_turn.ChatInput | chat_turn.ChatAnswer, websocket: EventSink
    ) -> str:
        host = self._host
        owner = file_history.current_request.get()
        if isinstance(turn_input, chat_turn.ChatAnswer) and owner is None:
            snapshot = await host.lg_agent.aget_state(host.config)
            saved = snapshot.values
            if saved.get("thread_id") == host.thread_id and saved.get("request_id"):
                owner = file_history.FileRequest(
                    host.settings.state_dir,
                    host.thread_id,
                    saved["request_id"],
                    await asyncio.to_thread(
                        file_history.resume_generation,
                        host.settings.state_dir,
                        host.thread_id,
                        snapshot.config.get("configurable", {}).get("checkpoint_id"),
                    ),
                )
        if owner is None:
            return await self.stream_turn(turn_input, websocket)
        async with self._request(owner):
            return await self.stream_turn(turn_input, websocket)

    async def stream_turn(
        self, turn_input: chat_turn.ChatInput | chat_turn.ChatAnswer, websocket: EventSink
    ) -> str:
        """Only the last segment is the final reply. Earlier ones appeared live."""
        host = self._host
        host._turn_websocket = websocket
        self.ended_at_tool = False
        text_parts: list[str] = []
        self.streamed = text_parts
        runner = chat_turn.ChatPass(
            host.lg_agent, host.config, host._gated_tool_risks, turn_input, uuid4()
        )
        drafts = self.doc_drafts or DocDrafts(websocket)
        attempt = _AttemptPresentation()

        async def finish_segment() -> None:
            # Keep argument IDs across an approval pause, and report the last
            # model response's usage without counting its context twice.
            calls, usage = runner.finish_segment()
            for call in calls:
                host._pending_tool_args[current_tool_name(call.tool)].append(
                    (call.call_id, call.args)
                )
            if usage:
                host._last_usage_metadata = usage
                await websocket.send_json(usage_event(usage))

        stream = runner.events(self.record)
        try:
            async for event in stream:
                if isinstance(event, chat_turn.ChatAttempt):
                    await attempt.receive(event, text_parts, drafts, websocket)
                    if host._stop_requested:
                        break
                    continue
                if event.draft and not host.plan_mode:
                    await drafts.update(
                        event.draft,
                        host.workspace_scope,
                        force=isinstance(event, chat_turn.ChatUpdate),
                    )
                if isinstance(event, chat_turn.ChatUpdate):
                    await self._show_update(event, websocket)
                    continue
                self.ended_at_tool = event.ends_turn
                if event.text:
                    text_parts.append(event.text)
                    delta = AgentDeltaEvent(type="agent_delta", text=event.text)
                    if event.attempt_id is not None:
                        delta["attempt_id"] = event.attempt_id
                    await websocket.send_json(delta)
                if result := event.result:
                    await drafts.finish(result.call_id, not result.error)
                    await finish_segment()
                    text_parts.clear()
                    name = result.name
                    args = _take_args(host._pending_tool_args[name], result.call_id)
                    if self.record and (scope := _timing_scope(host)) is not None:
                        self.record.result(name, result.value, result.error, scope, args)
                    await host._run_post_tool_use_hooks(name, args, result.value)
                    if name not in QUESTION_TOOL_NAMES and name not in TASK_DRAFT_TOOL_NAMES:
                        await websocket.send_json(
                            {
                                "type": "tool_result",
                                "tool_name": name,
                                "arguments": args,
                                "result": result.shown,
                                "is_error": result.error,
                            }
                        )
                if host._stop_requested:
                    break
        finally:
            await stream.aclose()
            if self.doc_drafts is None:
                await drafts.close()
        await finish_segment()
        return "".join(text_parts)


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
            with session.track_extra_folders():
                await run(session, text, websocket, *args, **kwargs)
        except Exception as error:
            recorder.failed(error)
            raise
        finally:
            session._turn_streamer.record = None
            session._turn_streamer.doc_drafts = None
            # A lost trace must never hide the turn's outcome or strand its preview (0045).
            with contextlib.suppress(Exception):
                recorder.finish(stopped=session._stop_requested, scope=_timing_scope(session))
            await drafts.close()

    return cast(_Turn, wrapper)
