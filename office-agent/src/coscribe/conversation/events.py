from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from .receipt_fields import HistoryEnvelope, HistoryReceipt
from .wire import MessageSavedEvent, SteersDeliveredEvent, TasksChangedEvent

if TYPE_CHECKING:
    from ..runtime_lg import chat_turn


class EventSink(Protocol):
    """Where a conversation's events go: a browser's WebSocket, or the CLI's own
    terminal stand-in. Only this one method is used."""

    async def send_json(self, data: Any) -> None: ...


class TurnSocket:
    """What a turn started by a tab writes to. A turn outlives the connection that started it (the
    person opens another conversation, which closes this one's socket), so its events go to
    whichever tab has the conversation open now, or nowhere, and it can ask for an approval only
    while one is open."""

    def __init__(self, session: Any, origin: Any) -> None:
        self._session = session
        self.origin = origin
        self.reconcile_on_rejoin = False
        self.request_id: str | None = None

    @property
    def can_resolve_approvals(self) -> bool:
        return bool(self._session._live_websocket is not None)

    async def send_json(self, data: Any) -> None:
        target = self._session._live_websocket
        if target is None:
            return
        # A deliberate Stop can finish before there is a saved input to
        # acknowledge. Identify that request, never the next ordinary send.
        if self.request_id and data["type"] == "tasks_changed" and self._session._stop_requested:
            stopped_request_id = self.request_id
            data = TasksChangedEvent(type="tasks_changed", stopped_request_id=stopped_request_id)
        with contextlib.suppress(Exception):  # the tab closed between the check and the send
            await target.send_json(data)


def keeps_running(session: Any, websocket: Any) -> bool:
    """Whether the turn a closed socket was driving goes on. One started by a tab does, unless it
    is parked on an approval or question and no tab is left to answer; any other turn is dropped
    with the socket it was given."""
    turn_socket = session._turn_websocket
    origin = getattr(turn_socket, "origin", None)
    if origin is None:
        return bool(turn_socket is not websocket)
    parked = any(
        not f.done()
        for request_id, f in session._pending_approvals.items()
        if request_id not in session._subagent_request_ids
    ) or any(not f.done() for f in session._pending_questions.values())
    return bool(origin is not websocket or session._live_websocket is not None or not parked)


class QueuedSteer(NamedTuple):
    id: str
    text: str
    images: list[str]
    sent_at: str

    @classmethod
    def capture(cls, key: str, text: str, images: list[str] | None) -> QueuedSteer:
        return cls(key, text, list(images or []), datetime.now(UTC).isoformat(timespec="seconds"))


async def deliver_steers(
    socket: EventSink | None, steers: list[QueuedSteer]
) -> list[tuple[str, list[str], str]]:
    if socket is not None:
        sent_at_by_id = {note.id: note.sent_at for note in steers}
        event = SteersDeliveredEvent(
            type="steers_delivered", ids=list(sent_at_by_id), sent_at_by_id=sent_at_by_id
        )
        with contextlib.suppress(Exception):  # The tab went away while the model took the notes.
            await socket.send_json(event)
    return [(note.text, note.images, note.sent_at) for note in steers]


class Saved(Protocol):
    async def __call__(self, message_id: str | None, *, failed: bool = False) -> None: ...


async def confirm(turn: chat_turn.ChatInput, saved: Saved | None, *, failed: bool = False) -> None:
    if saved is not None:
        await saved(turn.message.id, failed=failed)


class _History(Protocol):
    async def send_history(self, websocket: EventSink, *, paged: bool = False) -> None: ...


class _Host(Protocol):
    _live_websocket: Any
    _turn_websocket: Any
    _current_turn_task: asyncio.Task[None] | None

    @property
    def _history(self) -> _History: ...

    async def send_state(self, websocket: EventSink, *, with_turn: bool = False) -> None: ...

    async def finish_send_request(
        self, request_id: str | None, origin: Any, *, completed: bool
    ) -> None: ...


class _Snapshot(NamedTuple):
    pending: set[str]
    known: set[str]


class SendReceipts:
    """Explicit request IDs belong to a conversation, never to a tab or equal text."""

    def __init__(self) -> None:
        self._known: set[str] = set()
        self._pending: set[str] = set()
        self._saved: dict[str, str] = {}
        self._handled: set[str] = set()
        self._offline_failure_id: str | None = None

    def accept(self, request_id: str | None) -> bool:
        if request_id is None:
            return True
        if request_id in self._known:
            return False
        self._known.add(request_id)
        self._pending.add(request_id)
        return True

    def record_saved(
        self, request_id: str | None, message_id: str, *, cut: int | None, visible: bool
    ) -> None:
        if cut is None and request_id and request_id in self._pending and visible:
            self._saved[request_id] = message_id

    def record_handled(self, websocket: EventSink, *, consumed: bool = True) -> None:
        """Record an actually consumed input without inventing a saved history row."""
        if consumed and isinstance(websocket, TurnSocket):
            key = websocket.request_id
            if key is not None and key in self._pending:
                self._handled.add(key)

    def snapshot(self) -> _Snapshot:
        return _Snapshot(set(self._pending), set(self._known))

    def history_status(
        self, snapshot: _Snapshot, view_id: str | None, messages: Sequence[Any], show_pending: bool
    ) -> HistoryEnvelope:
        status = HistoryReceipt()
        if view_id is not None:
            status.update(HistoryReceipt(view_id=view_id))
        # Reveal only a generic failure for the currently visible prompt.
        interrupted_reply = bool(
            self._offline_failure_id and any(m.id == self._offline_failure_id for m in messages)
        )
        if interrupted_reply:
            status.update(HistoryReceipt(interrupted_reply=interrupted_reply))
        if view_id is not None and show_pending:
            visible_ids = {m.id for m in messages}
            saved_requests = [key for key, mid in self._saved.items() if mid in visible_ids]
            # A send may finish during this read. Until its saved input is
            # visible, this snapshot cannot declare that request unconfirmed.
            pending = snapshot.pending | self._pending | (self._known - snapshot.known)
            handled_requests = sorted(self._handled)
            pending_requests = sorted(pending - set(saved_requests) - set(handled_requests))
            status.update(
                HistoryReceipt(
                    saved_requests=saved_requests,
                    pending_requests=pending_requests,
                    handled_requests=handled_requests,
                )
            )
        return HistoryEnvelope(type="history", **status)

    def admitted(self, host: _Host, socket: EventSink) -> None:
        # Register the actual owning task before preparation/streaming so a
        # disconnect can distinguish this admitted send from an orphan.
        host._current_turn_task = asyncio.current_task()
        host._turn_websocket = socket
        self._offline_failure_id = None

    def note_offline_failure(self, message_id: str | None) -> None:
        self._offline_failure_id = message_id

    async def finish(
        self, host: _Host, request_id: str | None, origin: Any, *, completed: bool
    ) -> None:
        if request_id is None:
            return
        self._pending.discard(request_id)
        target = host._live_websocket
        if target is None:
            return
        if target is origin:
            handled_request_id = request_id if request_id in self._handled else None
            if handled_request_id is not None:
                with suppress(Exception):
                    await target.send_json(
                        TasksChangedEvent(
                            type="tasks_changed", handled_request_id=handled_request_id
                        )
                    )
            return
        # Capture the new tab's own replay cursor before any await.
        history = host._history
        with suppress(Exception):
            if not completed:
                await host.send_state(target, with_turn=True)
            await history.send_history(target)
            if completed:
                await target.send_json({"type": "tasks_changed"})

    @asynccontextmanager
    async def turn(
        self, host: _Host, websocket: EventSink, request_id: str | None
    ) -> AsyncIterator[None]:
        """The admitted turn owns settlement after the dispatcher hands it off."""
        if isinstance(websocket, TurnSocket):
            websocket.request_id = request_id
            websocket.reconcile_on_rejoin = request_id is not None
        try:
            yield
        finally:
            if isinstance(websocket, TurnSocket) and websocket.reconcile_on_rejoin:
                await host.finish_send_request(request_id, websocket.origin, completed=True)
            elif request_id is not None:
                self._pending.discard(request_id)


async def deliver_saved_receipt(
    socket: EventSink,
    request_id: str | None,
    view_id: str,
    message_id: str,
    *,
    visible: bool,
    matches: bool,
    displaced: Callable[[], bool],
    replay: Callable[[EventSink], Awaitable[None]],
) -> None:
    if not request_id:
        return
    with suppress(Exception):  # Originating tab may be closed.
        if visible:
            await socket.send_json(
                MessageSavedEvent(
                    type="message_saved",
                    request_id=request_id,
                    view_id=view_id,
                    message_id=message_id,
                )
            )
        # The live tab can change while sending the receipt.
        moved = displaced()
        if not matches or moved:
            await replay(socket)
        if moved:
            await socket.send_json({"type": "tasks_changed"})
