"""A conversation's checkpointed history: replaying it to a connecting tab, paging back
through what /compact folded away, /compact and /clear, and the edit and rewind of the
last message. It lives apart from ChatSessionLG because all of it is reads and rewrites
of the checkpoint; the session keeps the agent, the turn lock and the turn itself.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from ..runtime import COMPACT_INSTRUCTIONS
from ..runtime_lg import (
    CheckpointConversations,
    chat_turn,
    is_steer,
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

    @property
    def _approvals(self) -> ApprovalDecider: ...

    async def _run_observational_hooks(self, event: str, payload: dict[str, Any]) -> None: ...

    async def _handle_user_message_locked(
        self,
        text: str,
        websocket: EventSink,
        images: list[str] | None = None,
        *,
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


class ConversationHistory:
    def __init__(self, host: HistoryHost) -> None:
        self._host = host
        # Pagination cursor for load_older_messages, seeded on its first call (see
        # its docstring for why not at construction).
        self._history_boundary_config: dict[str, Any] | None = None
        self._history_known_message_ids: set[str] | None = None

    def title_path(self) -> Path:
        return thread_file(self._host.settings.state_dir, self._host.thread_id, ".title")

    async def send_history(self, websocket: EventSink) -> None:
        """One-shot replay of this thread's checkpointed messages, sent
        once right after send_state on every fresh WS connection (see
        app.py's ws_endpoint) -- fixes a real, live-reported bug: the
        chat log was otherwise only ever built up from live events during
        the *current* connection, so switching to (or reconnecting to) an
        existing thread showed a blank pane even though the model still
        remembered the whole conversation. See serialize_history_for_ws_lg
        for the entry shape and what's deliberately not perfectly handled
        (a /compact'd thread's synthetic summary message).

        A brand-new thread has no checkpointed messages yet, so this is a
        harmless no-op "history" event with an empty list -- no special
        casing needed for the new-thread path."""
        raw = await CheckpointConversations.current(self._host.lg_agent, self._host.config)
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
        # O(1) proxy for "does load_older_messages have anything to find"
        # -- a real full-history walk (that method's own, correct way to
        # know for sure) is too expensive to do unconditionally on every
        # connect; see _COMPACT_NOTE_PREFIX's own comment for why this
        # check is safe and accurate in practice.
        first_message = messages[0] if messages else None
        has_older = _is_compaction_summary(first_message)
        entries = view.entries
        older_entries = (
            serialize_history_for_ws_lg(await self._take_older_messages()) if has_older else None
        )
        prompt = self._host.active_run_prompt if show_pending else None
        if prompt is not None and not any(
            e["kind"] == "user" and e["text"] == prompt for e in entries
        ):
            entries.append({"kind": "user", "text": prompt})
        replay: dict[str, Any] = {"type": "history", "entries": entries, "has_older": has_older}
        if older_entries is not None:
            replay["older_entries"] = older_entries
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

    async def load_older_messages(self, websocket: EventSink) -> None:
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

    async def handle_edit_message(
        self,
        index: int,
        text: str,
        websocket: EventSink,
        images: list[str] | None = None,
    ) -> None:
        # Same _turn_lock serialization as handle_user_message -- an edit
        # is a new turn like any other, just one that first rewrites
        # history before running it.
        # The page already shows the edit; the stored history puts it back.
        if await self._host._checkpoint_upkeep.refuses_turn(websocket, self.send_history):
            return
        async with self._host._turn_lock:
            self._host._current_turn_task = asyncio.current_task()
            await self._handle_edit_message_locked(index, text, websocket, images=images)

    async def _handle_edit_message_locked(
        self,
        index: int,
        text: str,
        websocket: EventSink,
        images: list[str] | None = None,
    ) -> None:
        """Edit an earlier user turn and regenerate the conversation from
        there. `index` is 0-based, counting only HumanMessages -- the exact
        count the frontend's own `history` hydration already produces
        (every checkpointed HumanMessage maps 1:1 to one "user"-kind
        LogItem there), so no new id-plumbing between frontend and backend
        is needed to keep the two sides pointing at the same message.

        Truncates the checkpointed state back to (and including) the
        target HumanMessage via RemoveMessage/aupdate_state -- the same
        mechanism _handle_compact/_handle_clear already use, and safe to
        reuse here for the same reason: add_messages assigns every
        checkpointed message a real id on the way in (verified against
        langgraph.graph.message.add_messages's own source), so
        RemoveMessage(id=m.id) always targets a real, existing id. Once
        truncated, the edited text is re-run through the exact same turn
        path _handle_user_message_locked already uses for a freshly typed
        message -- an edit is not a special kind of turn, just one that
        starts from a rewound history."""
        await close_orphaned_tool_calls(self._host.lg_agent, self._host.config)
        state = await chat_turn.history_page(self._host.lg_agent, self._host.config)
        messages = state.transcript.messages
        if state.paused:
            await websocket.send_json(
                {"type": "error", "message": "Resolve the pending approval before editing."}
            )
            return

        human_positions = [
            i
            for i, m in enumerate(messages)
            if chat_turn.is_human(m)
            and not is_steer(m)
            and m.additional_kwargs.get("lc_source") != "summarization"
            and not str(m.content).startswith(_COMPACT_NOTE_PREFIX)
        ]
        if index < 0 or index >= len(human_positions):
            await websocket.send_json(
                {"type": "error", "message": f"No such message to edit (index {index})."}
            )
            return
        to_remove = messages[human_positions[index] :]
        # Editing a turn must keep its own file, even if a different viewer is open now.
        # The client has already truncated its display optimistically. Replay the intact
        # checkpoint on refusal before it can address another turn by the wrong index.
        opened = to_remove[0].response_metadata.get("coscribe_open_file")
        if opened is not None:
            try:
                if await reject_stale_file(self._host, opened, websocket):
                    await self.send_history(websocket)
                    return
            except asyncio.CancelledError:
                await self.send_history(websocket)
                raise
        # An edit that names no pictures changes the words only.
        if images is None:
            images = chat_turn.extract_images(to_remove[0].content) or None
        await chat_turn.remove_history(self._host.lg_agent, self._host.config, to_remove)

        await self._host._handle_user_message_locked(
            text, websocket, images=images, open_file=opened
        )

    async def handle_rewind_message(self, index: int, websocket: EventSink) -> None:
        # Same _turn_lock serialization as handle_edit_message -- see that
        # method's own comment.
        async with self._host._turn_lock:
            self._host._current_turn_task = asyncio.current_task()
            await self._handle_rewind_message_locked(index, websocket)

    async def _handle_rewind_message_locked(self, index: int, websocket: EventSink) -> None:
        """Undo the last question and its reply -- real, live-reported
        bug this fixes: the UI's "Rewind" button used to call
        handle_edit_message with the turn's own *unedited* text, which
        truncates and immediately reruns it -- that's retry (same
        question, new answer), not rewind. This only truncates; the
        frontend hands the original question text back to the composer
        instead of resubmitting it, so the user decides what happens next
        (edit it, discard it, or resend it unchanged). Same truncation
        mechanism and guards as _handle_edit_message_locked (pending-
        approval check, index range check), just without the rerun step
        at the end."""
        await close_orphaned_tool_calls(self._host.lg_agent, self._host.config)
        state = await chat_turn.history_page(self._host.lg_agent, self._host.config)
        messages = state.transcript.messages
        if state.paused:
            await websocket.send_json(
                {"type": "error", "message": "Resolve the pending approval before rewinding."}
            )
            return

        human_positions = [
            i
            for i, m in enumerate(messages)
            if chat_turn.is_human(m)
            and not is_steer(m)
            and m.additional_kwargs.get("lc_source") != "summarization"
            and not str(m.content).startswith(_COMPACT_NOTE_PREFIX)
        ]
        if index < 0 or index >= len(human_positions):
            await websocket.send_json(
                {"type": "error", "message": f"No such message to rewind (index {index})."}
            )
            return

        to_remove = messages[human_positions[index] :]
        await chat_turn.remove_history(self._host.lg_agent, self._host.config, to_remove)
        await websocket.send_json({"type": "rewound", "index": index})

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
