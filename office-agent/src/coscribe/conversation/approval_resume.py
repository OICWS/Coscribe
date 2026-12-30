"""Settling the approvals a paused graph is waiting on, and picking a paused graph up again
after the connection that started it went away."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractContextManager, asynccontextmanager, contextmanager
from contextvars import ContextVar
from typing import Any, Protocol

from ..config import Settings
from ..runtime_lg import (
    EXEC_POLICY_TOOL_NAMES,
    AutoApproveReason,
    CheckpointConversations,
    ExecPolicy,
    SilentSocket,
    chat_turn,
)
from ..tool_titles import current_tool_name
from ..tools import (
    QUESTION_TOOL_NAMES,
    TASK_DRAFT_TOOL_NAMES,
    ScheduledTriggerStore,
    WorkspaceScope,
    parse_run_thread_id,
)
from . import sent_pictures
from .approval_scope import similar_call
from .events import EventSink
from .turn_lock import TurnLock
from .turn_text import usage_event
from .wire import AskReason

_RECONNECT = ContextVar[list[Any] | None]("reconnecting_turn", default=None)
_Access = Callable[[WorkspaceScope | None], bool]


@contextmanager
def reconnecting(messages: list[Any] | None) -> Iterator[None]:
    token = _RECONNECT.set(messages)
    try:
        yield
    finally:
        _RECONNECT.reset(token)


def can_resolve_approvals(websocket: Any) -> bool:
    """True for a real client connection able to actually answer an
    approval_required prompt; False for a silent/background stand-in
    (runtime_lg/selfwake.py's SilentSocket, driving an unattended
    sleep/wake or Scheduled Task turn) where nobody is present to ever
    resolve one. Checked via a duck-typed attribute, not isinstance, so
    the selfwake module needs no import of this one. A real fastapi
    WebSocket has no such attribute, so it defaults True, unchanged.

    Calling _resolve_pending_approvals anyway when this is False would
    create a real asyncio.Future and await it, resolved only by a genuine
    incoming WS message that a silent caller will never send -- verified
    live, this hangs the calling coroutine forever, which for a poll-loop
    caller (poll_due_wakes/poll_due_scheduled_tasks) wedges the *entire*
    background poller on the very first unattended run that happens to
    touch a gated tool. Skipping the call instead leaves the interrupt
    durably paused in the checkpointer, exactly what
    resume_after_reconnect already expects to find and resolve once a
    real client opens that thread."""
    return getattr(websocket, "can_resolve_approvals", True)


class ApprovalAccess:
    """Current inputs for cards shown again, separate from their durable decisions."""

    def __init__(
        self, scope: Callable[[], WorkspaceScope | None], prompts: dict[str, dict[str, Any]]
    ) -> None:
        self._scope = scope
        self._prompts = prompts
        self._confirmation = ContextVar[
            tuple[str, dict[str, Any], str, asyncio.Future[bool | str]] | None
        ]("restored_answer", default=None)
        self._inputs: dict[str, _Access] = {}
        self._restricted: set[str] = set()

    def _allowed(self, request_id: str) -> bool:
        check = self._inputs.get(request_id)
        return check is None or check(self._scope())

    def can_approve(self, request_id: str) -> bool:
        return request_id not in self._restricted and self._allowed(request_id)

    def accepts(
        self, key: str, approved: bool, pending: dict[str, list[tuple[str, dict[str, Any]]]]
    ) -> bool:
        if self.can_approve(key):
            return True
        if approved:
            return False
        # Only the live stream has a second copy to echo on tool_result. Keep
        # its call ID and place in the queue. The audit and checkpoint are separate.
        if prompt := self._prompts.get(key):
            queue = pending.get(prompt["tool_name"], [])
            for index, (call_id, args) in enumerate(queue):
                if args == prompt["arguments"]:
                    queue[index] = call_id, {}
                    break
        return True

    @staticmethod
    def card(
        key: str,
        name: str,
        args: dict[str, Any],
        pictures: tuple[str | None, str | None],
        because: AskReason,
        reviewer_note: str | None,
    ) -> dict[str, Any]:
        similar = similar_call(name, args)
        before_preview, after_preview = pictures
        return {
            "type": "approval_required",
            "id": key,
            "tool_name": name,
            "arguments": args,
            "before_preview": before_preview,
            "after_preview": after_preview,
            "reviewer_note": reviewer_note,
            "asked_because": because,
            "allow_similar": similar.allow_similar if similar else None,
        }

    def display(
        self, event: dict[str, Any], *, visible: bool, messages: list[Any] | None = None
    ) -> dict[str, Any]:
        """Only project the wire payload. Preserve the original for recovery and refusal."""
        key = event["id"]
        if messages is not None:
            check = CheckpointConversations.approval_check(
                messages, event["tool_name"], event["arguments"]
            )
            if check is not None:
                self._inputs[key] = check
        if visible and self._allowed(key):
            self._restricted.discard(key)
            return event
        self._restricted.add(key)
        return {
            "type": "approval_required",
            "id": key,
            "tool_name": event["tool_name"],
            "arguments": {},
            "before_preview": None,
            "after_preview": None,
            "reviewer_note": None,
            "asked_because": event["asked_because"],
            "allow_similar": None,
            "restricted": True,
        }

    def blocked(self, name: str, args: dict[str, Any]) -> bool:
        turn = _RECONNECT.get()
        if turn is None:
            return False
        check = CheckpointConversations.approval_check(turn, name, args)
        return check is not None and not check(self._scope())

    def register(self, key: str, name: str, args: dict[str, Any]) -> None:
        if (turn := _RECONNECT.get()) is not None:
            if check := CheckpointConversations.approval_check(turn, name, args):
                self._inputs[key] = check

    def forget(self, key: str) -> None:
        self._inputs.pop(key, None)
        self._restricted.discard(key)

    @contextmanager
    def confirmation(
        self, name: str, args: dict[str, Any], key: str, answer: asyncio.Future[bool | str]
    ) -> Iterator[None]:
        token = self._confirmation.set((name, args, key, answer))
        try:
            yield
        finally:
            self._confirmation.reset(token)

    def confirmed(self, name: str, args: dict[str, Any]) -> tuple[str, bool | str] | None:
        prior = self._confirmation.get()
        if prior and prior[0] == name and prior[1] is args and not self.blocked(name, args):
            return prior[2], prior[3].result()
        return None


class ApprovalResumeHost(Protocol):
    """What resolving and resuming read and call on the session they belong to."""

    thread_id: str
    settings: Settings
    config: dict[str, Any]
    lg_agent: Any
    plan_mode: bool
    _gated_tool_risks: dict[str, str]
    _stop_requested: bool
    _turn_lock: TurnLock
    _current_turn_task: asyncio.Task[None] | None
    _turn_websocket: Any
    _last_usage_metadata: Any

    def is_workflow_run(self) -> bool: ...

    def track_extra_folders(self) -> AbstractContextManager[None]: ...

    def _auto_approves(self, name: str) -> AutoApproveReason | None: ...

    def _auto_review_active(self) -> bool: ...

    def _load_exec_policy(self) -> ExecPolicy: ...

    async def _decide_action_request(self, request: dict[str, Any], websocket: Any) -> Any: ...

    async def _stream_turn(self, turn_input: Any, websocket: EventSink) -> str: ...

    @property
    def _turn_streamer(self) -> Any: ...

    @property
    def _reconfigurer(self) -> Any: ...

    @property
    def _assembly(self) -> Any: ...


def _under_current_name(request: dict[str, Any]) -> dict[str, Any]:
    """A request checkpointed before a tool was renamed still carries the old id, which no
    approval rule names: undecided, it would reach the ungated path and run unasked."""
    return {**request, "name": current_tool_name(request["name"])}


class ApprovalResumer:
    def __init__(self, host: ApprovalResumeHost) -> None:
        self._host = host

    def decidable_unattended(self, request: dict[str, Any]) -> bool:
        """Whether the request can be settled with nobody present other than by refusing for
        lack of a person. A gated call that cannot must stay parked for someone to approve
        later, rather than be rejected and let the run carry on without it."""
        host = self._host
        name = request["name"]
        if name in QUESTION_TOOL_NAMES or name in TASK_DRAFT_TOOL_NAMES:
            return True
        ruled = host._assembly.read_rules.ruling(name, request["args"])
        if name not in host._gated_tool_risks:
            return ruled is None or ruled[0] == "deny"
        if host.plan_mode:
            return True
        if ruled is not None and ruled[0] == "ask":
            return False
        if host._auto_approves(name) is not None:
            return True
        if host._auto_review_active():
            return True
        if name in EXEC_POLICY_TOOL_NAMES:
            decision, _ = host._load_exec_policy().decide_call(name, request["args"])
            return decision != "prompt"
        return False

    @asynccontextmanager
    async def input_turn(self, socket: EventSink) -> AsyncIterator[bool]:
        """Only a wake must yield to a parked interrupt. Keep the lock through admission."""
        host = self._host
        admit = getattr(socket, "admit_wake", None) if isinstance(socket, SilentSocket) else None
        if admit is None:
            async with host._turn_lock:
                host._assembly.read_rules.new_turn()
                # A paused call must be found again as it was, so the change waits for it.
                if host._assembly.read_rules.unwatched() and not await chat_turn.chat_pauses(
                    host.lg_agent, host.config
                ):
                    host._reconfigurer.watch_reads()
                yield True
            return

        async def ready() -> bool:
            pauses = await chat_turn.chat_pauses(host.lg_agent, host.config)
            return not pauses and bool(admit(True))

        if not await host._turn_lock.try_acquire_if(ready):
            admit(False)
            yield False
            return
        try:
            host._assembly.read_rules.new_turn()
            host._reconfigurer.watch_reads()
            yield True
        finally:
            host._turn_lock.release()

    async def pictures(self, images: list[str] | None, socket: EventSink) -> tuple[list[str], str]:
        """What a turn's own message brings: its pictures, once the rules on reading allow them."""
        return await sent_pictures.message_pictures(self._host, images, socket)

    async def steers(self) -> list[tuple[str, list[str], str]]:
        return await sent_pictures.take_steers(self._host)

    async def resolve_pending_approvals(
        self, websocket: EventSink, *, pending_turn: list[Any] | None = None
    ) -> str | None:
        """While the graph is paused, decide every pending action request and resume, in a
        loop because a resumed turn can hit another gated call at once.

        Returns the last resumed call's narration, not every round joined: each round already
        streamed its own text as a bubble, so joining them duplicates it in the final reply,
        glued together with no separator. None, not "", when nothing was pending, so a caller
        can tell "nothing to resolve, keep your text" from "resolved, and the model said
        nothing further".

        Several tasks can be pending at once (two Agent calls in one model message).
        LangGraph then requires `Command(resume={interrupt_id: value})` per interrupt; one
        shared value raises. They are decided one after another, so a client must answer the
        first approval before the second is sent.
        """
        host = self._host
        agent = host.lg_agent
        config = host.config
        latest_text: str | None = None
        while (pauses := await chat_turn.chat_pauses(agent, config)) is not None:
            if not can_resolve_approvals(websocket) and not all(
                self.decidable_unattended(_under_current_name(request))
                for pause in pauses
                for request in pause.requests
            ):
                break
            resume_map: dict[str, Any] = {}
            for pause in pauses:
                with reconnecting(pending_turn):
                    decisions = [
                        await host._decide_action_request(_under_current_name(request), websocket)
                        for request in pause.requests
                    ]
                resume_map[pause.key] = {"decisions": decisions}
            pending_turn = None
            latest_text = await host._stream_turn(chat_turn.ChatAnswer(resume_map), websocket)
        return latest_text

    async def resume_after_reconnect(self, websocket: EventSink) -> None:
        """If the graph is still paused on an approval from before a dropped connection or a
        restart, redeliver it now: the checkpointer kept the pending state, this runs the
        delivery a fresh turn's approval uses. A no-op when nothing is pending.

        Under the turn lock: this runs as a background task right after connect, and without
        the lock it could race a user message sent at once on the same agent and config."""
        host = self._host
        if host.is_workflow_run():
            return
        async with host._turn_lock:
            host._current_turn_task = asyncio.current_task()
            # So that this connection closing releases the lock too: abandon_orphaned_turn
            # only cancels a turn driven by the socket that went away, and a question
            # redelivered here waits on it.
            host._turn_websocket = websocket
            # A turn hard-cancelled mid-tool also leaves state.next set, but with no
            # interrupt to redeliver; resuming it would re-run that tool, possibly minutes
            # of work the user just stopped.
            await chat_turn.close_orphaned_tool_calls(host.lg_agent, host.config)
            page = await chat_turn.history_page(host.lg_agent, host.config)
            if not page.paused:
                return
            # state.next is truthy, so the resolve loop runs at least once; `or ""` only
            # satisfies the type checker.
            with host.track_extra_folders():
                resumed = await self.resolve_pending_approvals(
                    websocket, pending_turn=page.transcript.messages
                )
            text = host._turn_streamer.reply(resumed or "")
            await self._record_resumed_run_status()
            await websocket.send_json({"type": "agent_message", "text": text})
            if host._last_usage_metadata is not None:
                await websocket.send_json(usage_event(host._last_usage_metadata))
            await websocket.send_json({"type": "tasks_changed"})

    async def _record_resumed_run_status(self) -> None:
        """A scheduled run that parked on an approval ended as "needs_approval"; once the
        approval is resolved and the turn finishes, the run record says how it ended."""
        host = self._host
        parsed = parse_run_thread_id(host.thread_id)
        if parsed is None:
            return
        trigger_id, run_id = parsed
        store = ScheduledTriggerStore(host.settings.state_dir)
        trigger = store.load(trigger_id)
        run = trigger.find_run(run_id) if trigger is not None else None
        if run is None or run.status != "needs_approval":
            return
        if await chat_turn.chat_pauses(host.lg_agent, host.config):
            return
        store.finish_run(trigger_id, run_id, "stopped" if host._stop_requested else "completed")
