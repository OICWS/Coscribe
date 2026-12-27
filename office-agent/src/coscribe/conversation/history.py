"""A conversation's checkpointed history: replaying it to a connecting tab, paging back
through what /compact folded away, /compact and /clear, and the edit and rewind of the
last message. It lives apart from ChatSessionLG because all of it is reads and rewrites
of the checkpoint; the session keeps the agent, the turn lock and the turn itself.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from ..runtime import COMPACT_INSTRUCTIONS
from ..runtime_lg import (
    CheckpointConversations,
    chat_turn,
    serialize_history_for_ws_lg,
)
from ..runtime_lg import render_transcript_lg as _render_transcript_lg
from ..thread_paths import thread_file
from ..tools import SCHEDULED_THREAD_PREFIX, TaskToolkit, WorkspaceScope
from .activity import FORKED_ACTIVITY
from .events import EventSink
from .export_text import conversation_markdown
from .preview_cleanup import copies
from .side_chat import answer_side_question
from .turn_lock import TurnLock
from .turn_text import reject_stale_file, usage_event

if TYPE_CHECKING:
    from ..config import Settings
    from .approvals import ApprovalDecider

# Shared between _handle_compact (which writes it as the first message of
# a fresh epoch) and send_history (which checks for it, below) -- lets
# send_history answer "might this thread have older history to page
# through" with an O(1) check on just the current checkpoint's own first
# message, instead of load_older_messages' own full backward walk (real,
# live-reported bug this avoids: the frontend used to offer "load older
# messages" unconditionally on *every* thread, including a brand new one
# with nothing to load).
_COMPACT_NOTE_PREFIX = "[Earlier conversation compacted to save context.]"


def _is_compaction_summary(message: Any) -> bool:
    return chat_turn.is_human(message) and (
        str(message.content).startswith(_COMPACT_NOTE_PREFIX)
        or message.additional_kwargs.get("lc_source") == "summarization"
    )


close_orphaned_tool_calls = chat_turn.close_orphaned_tool_calls
logger = logging.getLogger(__name__)


class Saved(Protocol):
    async def __call__(self, message_id: str | None, *, failed: bool = False) -> None: ...


class CheckpointUpkeep:
    """Keeps a chat's checkpoints bounded and stops its turns before the disk fills (Bug 51).
    Scheduled and workflow runs retry from older checkpoints, so they are never pruned."""

    def __init__(self, host: Any) -> None:
        self._host = host
        self._task: asyncio.Task[None] | None = None
        self._stopped = False
        self._chat = not host.thread_id.startswith(SCHEDULED_THREAD_PREFIX)
        if self._chat:
            CheckpointConversations.bound(host.checkpointer, host.thread_id, self._low_space)

    async def refuses_turn(
        self,
        websocket: EventSink,
        restore: Callable[[EventSink], Awaitable[None]] | None = None,
    ) -> bool:
        free = CheckpointConversations.short_of_start(self._host.checkpointer)
        if free is None:
            return False
        if restore is not None:
            await restore(websocket)
        await websocket.send_json({"type": "error", "message": _low_space_text(free, False)})
        return True

    def _low_space(self, free: int) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._host.request_stop()
        socket = self._host._live_websocket
        if socket is not None:
            message = {"type": "error", "message": _low_space_text(free, True)}
            asyncio.get_running_loop().create_task(socket.send_json(message))

    def after_turn(self) -> None:
        self._stopped = False
        if not self._chat or (self._task is not None and not self._task.done()):
            return
        saver = self._host.checkpointer
        if hasattr(saver, "start_prune"):
            self._task = saver.start_prune(self._prune)
        else:
            self._task = asyncio.create_task(self._prune())

    async def _prune(self) -> None:
        thread_id = self._host.thread_id
        try:
            await CheckpointConversations.prune(self._host.checkpointer, thread_id)
        except Exception:  # noqa: BLE001 -- storage upkeep never fails the conversation
            logger.warning("Could not prune old checkpoints of %s", thread_id, exc_info=True)


def _low_space_text(free: int, stopped: bool) -> str:
    size = f"{free / 1024**3:.1f} GB" if free >= 1024**3 else f"{free // 1024**2} MB"
    if stopped:
        return (
            f"Only {size} is free on the disk that holds Coscribe's data, so this task "
            "stopped before the disk filled up. Free up space, then send a message to go on."
        )
    return (
        f"Only {size} is free on the disk that holds Coscribe's data. "
        "Free up at least 1 GB, then send your message again."
    )


class HistoryHost(Protocol):
    """What the history reads and calls on the session it belongs to."""

    thread_id: str
    settings: Settings
    config: dict[str, Any]
    lg_agent: Any
    model: Any
    active_run_prompt: str | None
    _last_usage_metadata: chat_turn.UsageMetadata | None
    _turn_lock: TurnLock
    _current_turn_task: asyncio.Task[None] | None
    _checkpoint_upkeep: CheckpointUpkeep

    def history_scope(self) -> WorkspaceScope | None: ...

    def reset_context_usage(self, tokens_saved: int | None = None) -> None: ...

    def workspace_scope(self) -> WorkspaceScope: ...

    _live_websocket: Any

    def via(self, websocket: EventSink) -> EventSink: ...

    @property
    def checkpointer(self) -> Any: ...

    @property
    def _approvals(self) -> ApprovalDecider: ...

    async def _run_observational_hooks(self, event: str, payload: dict[str, Any]) -> None: ...

    async def _handle_user_message_locked(
        self,
        text: str,
        websocket: EventSink,
        images: list[str] | None = None,
        *,
        saved: Saved | None = None,
        notice: bool = False,
        artifact: str | None = None,
        design_system: dict[str, Any] | None = None,
        open_file: dict[str, str] | None = None,
    ) -> None: ...


class _Epoch(NamedTuple):
    """What a compaction folded away: its messages, the checkpoint they were read from, and the ids
    of every message read so far."""

    messages: list[Any]
    cursor: dict[str, Any]
    known: set[str]


def _fingerprint(entry: dict[str, Any]) -> bytes:
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).digest()


class _View(NamedTuple):
    checkpoint: str | None
    ids: tuple[str, ...]
    users: tuple[str | None, ...]
    content: tuple[bytes, ...]

    @classmethod
    def capture(cls, page: chat_turn.HistoryPage, entries: list[dict[str, Any]]) -> _View:
        # Withheld placeholders occupy a position but must never confer an identity.
        users = [e for e in entries if e["kind"] == "user"]
        return cls(
            (page.cursor or {}).get("configurable", {}).get("checkpoint_id"),
            tuple(m.id for m in page.transcript.messages),
            tuple(e.get("message_id") for e in users),
            tuple(_fingerprint(user) for user in users),
        )


class _Target(NamedTuple):
    view: _View
    key: str
    ordinal: int


_PAGE_SIZE = 40


class _Display:
    """One socket's active epoch. Keep proof of the authorized replay, never its text."""

    def __init__(self, host: HistoryHost, view: _View, entries: list[dict[str, Any]]) -> None:
        self.view = view
        self.next_cursor = ""
        self.hidden = set(view.users)
        self.remaining = [_fingerprint(e) for e in entries]
        source = CheckpointConversations(host.checkpointer, lambda _: host.history_scope())
        self.pages = source.stored_pages(host.thread_id, limit=_PAGE_SIZE)

    async def take(self) -> list[dict[str, Any]]:
        page = await anext(self.pages, None)
        if page is None or page.checkpoint_id != self.view.checkpoint:
            raise CheckpointConversations.FullHistoryRequired
        entries = page.transcript.entries
        # Only one-to-one text rows qualify. Recheck the scoped entries against the
        # full identity proof before making any previously unloaded user editable.
        if not entries or len(entries) != len(page.transcript.messages):
            raise CheckpointConversations.FullHistoryRequired
        for message, entry in zip(page.transcript.messages, entries, strict=True):
            if entry["kind"] == "user":
                if message.id not in self.hidden:
                    raise CheckpointConversations.FullHistoryRequired
                entry["message_id"] = message.id
                self.hidden.remove(message.id)
        if self.remaining[-len(entries) :] != [_fingerprint(e) for e in entries]:
            raise CheckpointConversations.FullHistoryRequired
        del self.remaining[-len(entries) :]
        if bool(self.remaining) != page.has_more or bool(self.hidden) != page.has_more:
            raise CheckpointConversations.FullHistoryRequired
        self.next_cursor = uuid.uuid4().hex if page.has_more else ""
        return entries


class ConversationHistory:
    def __init__(self, host: HistoryHost) -> None:
        self._host = host
        # Pagination cursor for load_older_messages, seeded on its first call (see
        # its docstring for why not at construction).
        self._history_boundary_config: dict[str, Any] | None = None
        self._history_known_message_ids: set[str] | None = None
        self._view: _View | None = None
        self._view_id: str | None = None
        self._requests: set[str] = set()
        self._display: _Display | None = None

    def use_message_ids(self, enable: bool) -> None:
        self._view_id = uuid.uuid4().hex if enable else None

    def title_path(self) -> Path:
        return thread_file(self._host.settings.state_dir, self._host.thread_id, ".title")

    async def _first_page(self, replay: dict[str, Any], view: _View, messages: list[Any]) -> None:
        # A plan, tool result, attachment or compacted epoch can supply controls
        # elsewhere in the tab. Keep its existing complete replay.
        entries = replay["entries"]
        if (
            not view.checkpoint
            or not view.users
            or not all(view.users)
            or len(entries) <= _PAGE_SIZE
            or len(entries) != len(messages)
            or entries[-1]["kind"] != "agent"
            or any(
                m.type not in ("human", "ai")
                or getattr(m, "tool_calls", None)
                or m.response_metadata.get("coscribe_open_file")
                for m in messages
            )
            or any(
                e["kind"] not in ("user", "agent")
                or e.keys() - {"kind", "text", "sent_at", "message_id"}
                for e in entries
            )
        ):
            return
        display = _Display(self._host, view, entries)
        latest = await display.take()
        if self._view is not view or self._host._turn_lock.locked():
            raise CheckpointConversations.FullHistoryRequired
        if display.next_cursor:
            self._display = display
            replay.update(entries=latest, has_older=True, page_cursor=display.next_cursor)

    async def send_history(self, websocket: EventSink, *, paged: bool = False) -> None:
        """Keep the full graph proof for identity and approvals even on a paged connection."""
        self._display = None
        page = await chat_turn.history_page(self._host.lg_agent, self._host.config)
        raw = page.transcript
        scope = self._host.history_scope()
        view = raw.visible(scope)
        messages = view.messages
        # A visible turn keeps its original messages. A withheld turn is removed or
        # replaced by a notice. Cached questions and document previews belong to the
        # active turn, even when the main folder is still readable.
        show_pending = scope is not None and (
            not raw.messages or bool(messages and messages[-1] is raw.messages[-1])
        )
        self._history_boundary_config = None
        self._history_known_message_ids = None
        # Only a summary can precede an archived epoch.
        first_message = messages[0] if messages else None
        has_older = _is_compaction_summary(first_message)
        entries = serialize_history_for_ws_lg(
            messages, active=raw.messages if self._view_id is not None else None
        )
        older_entries = (
            serialize_history_for_ws_lg(await self._take_older_messages()) if has_older else None
        )
        prompt = self._host.active_run_prompt if show_pending else None
        if prompt is not None and not any(
            e["kind"] == "user" and e["text"] == prompt for e in entries
        ):
            entries.append({"kind": "user", "text": prompt})
        replay: dict[str, Any] = {"type": "history", "entries": entries, "has_older": has_older}
        if self._view_id is not None:
            self._view_id = replay["view_id"] = uuid.uuid4().hex
            self._view = _View.capture(page, entries)
        if older_entries is not None:
            replay["older_entries"] = older_entries
        elif (
            paged
            and self._view
            and not page.paused
            and not self._host._turn_lock.locked()
            and not self._host._approvals.open_prompts
            and prompt is None
            and show_pending
        ):
            try:
                await self._first_page(replay, self._view, raw.messages)
            except CheckpointConversations.FullHistoryRequired:
                # The head or grants may have changed during the asynchronous read.
                await self.send_history(websocket)
                return
        await websocket.send_json(replay)
        # The replay replaces what the tab shows; a turn still waiting on a
        # question or approval (a run's, an investigation's) asks this tab too.
        prompts = self._host._approvals
        for event in list(prompts.open_prompts.values()):
            if event["type"] == "approval_required" and "tool_name" in event:
                event = prompts.access.display(event, visible=show_pending, messages=raw.messages)
            elif not show_pending:
                continue
            await websocket.send_json(event)

    async def load_older_messages(
        self, websocket: EventSink, page_cursor: str | None = None
    ) -> None:
        display = self._display
        if display is not None or page_cursor is not None:
            if not display or not page_cursor or page_cursor != display.next_cursor:
                return
            try:
                entries = await display.take()
                if display.view is not self._view:
                    raise CheckpointConversations.FullHistoryRequired
            except CheckpointConversations.FullHistoryRequired:
                if self._display is display:
                    await self.send_history(websocket)
                return
            if self._display is not display:
                return
            batch: dict[str, Any] = {
                "type": "older_messages",
                "entries": entries,
                "page_cursor": page_cursor,
                "has_more": bool(display.next_cursor),
            }
            if display.next_cursor:
                batch["next_cursor"] = display.next_cursor
            else:
                self._display = None
            await websocket.send_json(batch)
            return
        older = await self._take_older_messages()
        await websocket.send_json(
            {
                "type": "older_messages",
                "entries": serialize_history_for_ws_lg(older),
                "has_more": bool(older),
            }
        )

    async def _take_older_messages(self) -> list[Any]:
        """Reveal the preceding compacted epoch from versioned checkpoints.

        Within an epoch, earlier message IDs are a subset of the current ones. The
        first checkpoint containing unseen IDs therefore holds the preceding epoch's
        complete messages. Retain its cursor and IDs to avoid returning that epoch twice.

        Initialize from the current state only when paging starts: messages may have
        arrived since connection. send_history resets this cursor when replay replaces
        what the client displays. Read checkpoints individually because LangGraph eagerly
        consumes each history request while SQLite holds the shared saver lock.
        """
        older = await self._older_epoch(
            self._history_boundary_config, self._history_known_message_ids
        )
        if older is None:
            return []
        self._history_boundary_config = older.cursor
        self._history_known_message_ids = older.known
        # has_more is a hint to keep offering "load older", not a real
        # lookahead -- true whenever this call itself found a batch, even
        # on the very last one (confirming there's truly nothing earlier
        # would mean walking one epoch further just to check, every time).
        # An empty result is the one unambiguous "nothing left" signal;
        # the frontend is expected to stop offering it only then, not on
        # has_more alone.
        return CheckpointConversations.visible_messages(older.messages, self._host.history_scope())

    async def _older_epoch(
        self, cursor: dict[str, Any] | None, known: set[str] | None
    ) -> _Epoch | None:
        """The epoch before the one at `cursor` (the current one without it), where `known` are the
        ids of the messages already read."""
        current_state = await chat_turn.history_page(
            self._host.lg_agent, cursor or self._host.config
        )
        epoch = current_state.transcript.messages
        if not epoch or not _is_compaction_summary(epoch[0]):
            return None
        if cursor is None or known is None:
            cursor, known = current_state.cursor, {m.id for m in epoch}
        boundary = cursor
        while True:
            snapshot = await chat_turn.previous_page(
                self._host.lg_agent, self._host.config, boundary
            )
            if snapshot is None or snapshot.cursor is None:
                return None
            boundary = snapshot.cursor
            snapshot_messages = snapshot.transcript.messages
            snapshot_ids = {m.id for m in snapshot_messages}
            # Edits and rewinds remove IDs too; only crossing the summary's own
            # checkpoint boundary may reveal archived conversation messages.
            if epoch[0].id not in snapshot_ids and not snapshot_ids <= known:
                older = [m for m in snapshot_messages if m.id not in known]
                return _Epoch(older, snapshot.cursor, known | {m.id for m in older})

    async def _handle_compact(self, websocket: EventSink) -> None:
        """Replace model context with a summary, retaining checkpoints for display.

        The graph injects the system prompt on each call, so it need not be restored.
        Check pending approvals in case a fresh process has not resumed its interrupt.
        """
        state = await chat_turn.history_page(self._host.lg_agent, self._host.config)
        messages = state.transcript.messages
        if len(messages) < 4:
            await websocket.send_json({"type": "error", "message": "Nothing much to compact yet."})
            return
        if state.paused:
            await websocket.send_json(
                {
                    "type": "error",
                    "message": "Resolve the pending approval before compacting.",
                }
            )
            return

        await self._host._run_observational_hooks(
            "PreCompact",
            {"event": "PreCompact", "thread_id": self._host.thread_id, "agent_name": "coordinator"},
        )
        start = time.perf_counter()
        visible = state.transcript.visible(self._host.history_scope()).messages
        if not visible:
            await websocket.send_json({"type": "error", "message": "Nothing much to compact yet."})
            return
        summary = (
            await chat_turn.summarize(
                self._host.model, COMPACT_INSTRUCTIONS, _render_transcript_lg(visible)
            )
            or "(no summary)"
        )
        note = f"{_COMPACT_NOTE_PREFIX}\n\n{summary}"
        tasks = TaskToolkit(self._host.thread_id, self._host.settings.state_dir).open_tasks_note()
        if tasks:
            note = f"{note}\n\n{tasks}"
        title_path = self.title_path()
        if not title_path.exists():
            first_user = next(
                (e["text"] for e in serialize_history_for_ws_lg(visible) if e["kind"] == "user"),
                "",
            )
            if first_user:
                title_path.write_text(first_user[:200], encoding="utf-8")
        tokens_saved, after = await chat_turn.compact_history(
            self._host.lg_agent, self._host.config, messages, note
        )
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        await self._host._run_observational_hooks(
            "PostCompact",
            {
                "event": "PostCompact",
                "thread_id": self._host.thread_id,
                "agent_name": "coordinator",
                "before": len(messages),
                "after": after,
                "elapsed_ms": elapsed_ms,
                "tokens_saved": tokens_saved,
            },
        )
        host = self._host
        self._view = None
        host.reset_context_usage(tokens_saved)
        await websocket.send_json(
            {
                "type": "compacted",
                "before": len(messages),
                "after": after,
                "elapsed_ms": elapsed_ms,
                "tokens_saved": tokens_saved,
            }
        )
        if host._last_usage_metadata is not None:
            await websocket.send_json(usage_event(host._last_usage_metadata))

    async def _handle_clear(self, websocket: EventSink) -> None:
        """Wipe this thread's conversation history and start fresh -- unlike
        /compact (collapses down to a summary note), this discards it
        outright. Doesn't touch plan_mode/accept_edits (session-level UI
        toggles, not conversation content) -- matches ChatSession's
        _handle_clear.
        Same pending-approval guard as _handle_compact -- see that
        docstring for why an aupdate_state call shouldn't race a paused
        interrupt task. With _turn_lock now serializing every turn (see
        __init__), this specific check is unreachable through ordinary
        concurrent messaging -- a /clear sent while another turn is
        pending on approval queues behind _turn_lock instead of racing it,
        so by the time this method actually runs, that turn has already
        been resolved one way or another (see test_clear_queues_behind_a_
        pending_turn_instead_of_racing_it). Kept anyway as a defensive
        backstop for the one window that still isn't covered by the lock:
        a fresh process restart, where the checkpointer still shows a
        genuinely pending interrupt from before the restart but this new
        ChatSessionLG's own _turn_lock is unheld, so a /clear racing
        resume_after_reconnect for the lock could in principle win it
        first."""
        state = await chat_turn.history_page(self._host.lg_agent, self._host.config)
        if state.paused:
            await websocket.send_json(
                {"type": "error", "message": "Resolve the pending approval before clearing."}
            )
            return
        await chat_turn.remove_history(self._host.lg_agent, self._host.config)
        self._view = None
        self._display = None
        self._host.reset_context_usage()
        await websocket.send_json({"type": "cleared"})

    async def export_markdown(self) -> str:
        """The whole conversation, with what /compact folded away. It keeps its own place in the
        older epochs, so a tab that pages back is not moved."""
        parts = [await self._current_entries()]
        older = await self._older_epoch(None, None)
        while older is not None:
            messages = CheckpointConversations.visible_messages(
                older.messages, self._host.history_scope()
            )
            parts.append(serialize_history_for_ws_lg(messages))
            older = await self._older_epoch(older.cursor, older.known)
        entries = [entry for part in reversed(parts) for entry in part]
        return conversation_markdown(self._host.thread_id, entries)

    async def _current_entries(self) -> list[dict[str, Any]]:
        view = await CheckpointConversations.current(self._host.lg_agent, self._host.config)
        return view.visible(self._host.history_scope()).entries

    async def answer_side_question(self, messages: Sequence[Mapping[str, str]]) -> str:
        """Side chat: answered from the conversation as it is now, adding nothing to it."""
        now = conversation_markdown(self._host.thread_id, await self._current_entries())
        return await answer_side_question(self._host.model, now, messages)

    async def _current_messages(self) -> list[Any]:
        view = await CheckpointConversations.current(self._host.lg_agent, self._host.config)
        return view.messages

    def accept_request(self, data: dict[str, Any]) -> bool:
        if "request_id" not in data:
            return bool(data["type"] == "user_message")
        key = data["request_id"]
        if (
            self._view_id is None
            or not isinstance(key, str)
            or not key
            or key.strip() != key
            or key in self._requests
        ):
            return False
        self._requests.add(key)
        return True

    def receipt(
        self, websocket: EventSink, request_id: str | None, *, cut: int | None = None
    ) -> Saved | None:
        """Correlate one input with its committed original, never with matching text."""
        view_id = self._view_id
        if view_id is None:
            # Old tabs cannot correlate a receipt or prove which message they selected.
            return None

        async def acknowledge(message_id: str | None, *, failed: bool) -> None:
            page = await chat_turn.committed_history(self._host.checkpointer, self._host.config)
            if not page or not message_id or view_id != self._view_id:
                return
            current = self._capture(page)
            before = self._view
            if not current.checkpoint or (before and message_id in before.ids):
                return
            # Compare the authorized prefix too. A concurrent append or auto-compaction
            # can change what is on screen even when the new input is unambiguous.
            expected = before.content[:cut] if before else ()
            matches = current.users[-1:] == (message_id,) and current.content[:-1] == expected
            if matches and failed and page.paused and not self._host._approvals.open_prompts:
                # A failed model task leaves pending writes too. The turn still holds the
                # lock. Reconnect's repair skips interrupts and creates a new checkpoint,
                # so verify the saved input again before binding the view to it.
                if await close_orphaned_tool_calls(self._host.lg_agent, self._host.config):
                    return await acknowledge(message_id, failed=False)
            if matches:
                self._view = current
            if not request_id:
                return
            with contextlib.suppress(Exception):  # The originating tab may have closed.
                if message_id in current.users:
                    await websocket.send_json(
                        {
                            "type": "message_saved",
                            "request_id": request_id,
                            "view_id": view_id,
                            "message_id": message_id,
                        }
                    )
                # Streaming follows the newest watcher. Finish a displaced sender's
                # optimistic turn with its own grant-filtered replay.
                displaced = websocket is not self._host._live_websocket
                if not matches or displaced:
                    await self.send_history(websocket)
                if displaced:
                    await websocket.send_json({"type": "tasks_changed"})

        async def saved(message_id: str | None, *, failed: bool = False) -> None:
            try:
                await acknowledge(message_id, failed=failed)
            except Exception:  # A lost receipt must not hide the reply.
                logger.warning("Could not verify the saved input", exc_info=True)

        return saved

    def _capture(self, page: chat_turn.HistoryPage) -> _View:
        raw = page.transcript
        view = raw.visible(self._host.history_scope())
        entries = serialize_history_for_ws_lg(view.messages, active=raw.messages)
        return _View.capture(page, entries)

    def target(self, frame: dict[str, Any]) -> _Target | None:
        """Freeze what this socket saw before a turn or connector wait can change it."""
        view = self._view
        if not view or not view.checkpoint or self._host._approvals.open_prompts:
            return None
        if frame["type"] == "edit_message":
            images = frame.get("images")
            if images is not None and (
                not isinstance(images, list) or not all(isinstance(image, str) for image in images)
            ):
                return None
        elif "request_id" in frame:
            return None
        # A queued index may have been selected on a different socket, before
        # this replay. A fresh view cannot establish which original it meant.
        key = frame.get("message_id")
        if (
            self._view_id is None
            or "index" in frame
            or frame.get("view_id") != self._view_id
            or not isinstance(key, str)
            or not key
            or (self._display is not None and key in self._display.hidden)
            or view.users.count(key) != 1
        ):
            return None
        return _Target(view, key, view.users.index(key))

    async def _refuse(self, websocket: EventSink, action: str) -> None:
        await websocket.send_json(
            {
                "type": "error",
                "message": f"No such message to {action} in this view. Reload the conversation.",
            }
        )
        await self.send_history(websocket)

    async def _current_suffix(self, target: _Target) -> list[Any]:
        host = self._host
        state = await chat_turn.history_page(host.lg_agent, host.config)
        if state.paused or self._capture(state) != target.view:
            return []
        committed = await chat_turn.committed_history(host.checkpointer, host.config)
        if (
            not committed
            or committed.paused
            or self._view is not target.view
            or self._capture(committed) != target.view
            or host._approvals.open_prompts
        ):
            return []
        return committed.transcript.messages[target.view.ids.index(target.key) :]

    async def change_message(
        self, target: _Target | None, data: dict[str, Any], websocket: EventSink
    ) -> None:
        host = self._host
        edit = data["type"] == "edit_message"
        action = "edit" if edit else "rewind"
        if edit and await host._checkpoint_upkeep.refuses_turn(websocket, self.send_history):
            return
        if not target or (
            edit and (not isinstance(data.get("text"), str) or not self.accept_request(data))
        ):
            await self._refuse(websocket, action)
            return
        async with host._turn_lock:
            host._current_turn_task = asyncio.current_task()
            suffix = await self._current_suffix(target)
            if not suffix:
                await self._refuse(websocket, action)
                return
            opened = suffix[0].response_metadata.get("coscribe_open_file")
            if edit and opened is not None:
                try:
                    if await reject_stale_file(host, opened, websocket):
                        await self.send_history(websocket)
                        return
                except asyncio.CancelledError:
                    await self.send_history(websocket)
                    raise
                # The file digest yielded the event loop. Recheck the grant and head.
                suffix = await self._current_suffix(target)
                if not suffix:
                    await self._refuse(websocket, action)
                    return
            await chat_turn.remove_history(host.lg_agent, host.config, suffix)
            if edit:
                images = data.get("images")
                if images is None:
                    images = chat_turn.extract_images(suffix[0].content) or None
                await host._handle_user_message_locked(
                    data["text"],
                    host.via(websocket),
                    images=images,
                    open_file=opened,
                    saved=self.receipt(websocket, data.get("request_id"), cut=target.ordinal),
                )
            else:
                page = await chat_turn.committed_history(host.checkpointer, host.config)
                current = self._capture(page) if page else None
                if current is None or current.users != target.view.users[: target.ordinal]:
                    await self.send_history(websocket)
                    return
                self._view = current
                reply: dict[str, Any] = {"type": "rewound", "index": target.ordinal}
                if self._view_id is not None:
                    reply.update(message_id=target.key, view_id=self._view_id)
                await websocket.send_json(reply)
                if self._display:
                    await self.send_history(websocket)

    async def fork_into(self, thread_id: str) -> str | None:
        """Copies this conversation into the empty thread `thread_id`. Only the current context
        goes: what a /compact folded away stays with the original. Returns why it can't, in words
        for the person, or None once copied."""
        if self._host._turn_lock.locked():
            return "Wait for this reply to finish before forking."
        with copies.one():
            state = await chat_turn.history_page(self._host.lg_agent, self._host.config)
            if state.paused:
                return "Resolve the pending approval before forking."
            messages = state.transcript.messages
            if not messages:
                return "There is nothing to fork yet."
            # A call stopped mid-run has no answer; the copy must not start with a broken history.
            inherited = CheckpointConversations.fork_outputs(
                messages, self._host.settings.state_dir, self._host.thread_id
            )
            await chat_turn.fork_history(self._host.lg_agent, thread_id, inherited, FORKED_ACTIVITY)
        return None
