"""Read the transcript and tool outcomes of a single checkpoint without running the graph."""

from __future__ import annotations

import asyncio
import re
import sqlite3
from collections import Counter
from collections.abc import AsyncGenerator, Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.messages.notification import get_notification_metadata

from .. import tools
from ..config import Settings
from ..runtime import Environments, redactor
from ..state_files import UnreadableChat
from ..thread_paths import script_output_dir
from ..tool_titles import current_tool_name
from ..tools import (
    SCHEDULED_THREAD_PREFIX,
    ConversationTranscript,
    MessagingStore,
    WorkspaceScope,
    all_skills,
)
from .chat_search import (
    ChatMatch,
    ChatMatches,
    HistoricalMessage,
    HistoryChanged,
    MessageRetrieval,
    newest_match,
    original_messages,
    words,
)
from .chat_store import ChatSaver, FullHistoryRequired
from .checkpoints import (
    bound_thread,
    open_checkpointer,
    prune_all,
    prune_superseded_checkpoints,
    short_of_start,
)
from .messages import (
    attached_files_note,
    extract_text,
    is_plan_check,
    is_steer,
    serialize_history_for_ws_lg,
    split_attached_files,
    starts_a_turn,
    strip_mode_note,
    tool_called_at,
    tool_result_value,
)


def _allowed(scope: WorkspaceScope, path: str, root: str | None) -> Path | None:
    try:
        # A relative name must not silently refer to a different file after a workspace switch.
        expanded = Path(path).expanduser()
        if root and not expanded.is_absolute():
            original = Path(root) / expanded
            if not original.is_absolute():
                return None
            return scope.resolve(str(original))
        return scope.resolve(path)
    except (OSError, ValueError, RuntimeError):
        return None


def _paths(value: Any) -> Iterator[str]:
    if isinstance(value, list):
        for item in value:
            yield from _paths(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "paths" and isinstance(item, list):
                yield from (path for path in item if isinstance(path, str))
            elif isinstance(item, str) and (key == "path" or key.endswith("_path")):
                yield item
            else:
                yield from _paths(item)


_INHERITED = "coscribe_inherited_output"


# (original workspace, path, plugin). None marks unknown legacy provenance.
_Input = tuple[str | None, str, str | None] | None
_INPUTS = "coscribe_summary_inputs"
_PREVIEW = "coscribe_preview"


def _file_input(root: str | None, path: str) -> _Input:
    # Keep explicit file references distinct from legacy bare preview names
    # through repeated compactions without changing the stored tuple format.
    return root, f"./{path}" if WorkspaceScope.preview_name(path) else path, None


def _image_input(root: str | None, path: str, result: ToolMessage | None) -> _Input:
    if result is not None and isinstance(result.content, list):
        note = tool_result_value(result.content)
        if isinstance(note, dict) and note.get("pictures") and note.get("path") == f"./{path}":
            if not root or not Path(root).is_absolute():
                return None
            return _file_input(root, path)
    return _PREVIEW, path, None


def _review_inputs(names: Any, root: str | None, *, completed: bool) -> Iterator[_Input]:
    if not isinstance(names, str):
        yield None
        return
    for name in names.split(","):
        if path := name.strip():
            # ReviewWork can only load generated names. An ordinary path in a
            # completed review still needs the original workspace's file check.
            if completed and not WorkspaceScope.preview_name(path):
                yield _file_input(root, path)
            else:
                yield _PREVIEW, path, None


def _called_tool(call: dict[str, Any]) -> dict[str, Any]:
    from .tool_deferral import unwrap_use_tool_call

    args = call.get("args")
    if not isinstance(args, dict):
        return call
    name, args = unwrap_use_tool_call(call.get("name", ""), args)
    return {**call, "name": current_tool_name(name), "args": args}


def _call_inputs(
    call: dict[str, Any],
    root: str | None,
    inherited: dict[str, Any],
    result: ToolMessage | None,
    *,
    current_turn: bool = False,
) -> Iterator[_Input]:
    args = call.get("args")
    tool = call.get("name")
    if isinstance(args, dict):
        if tool == "ReviewWork" and args.get("preview_name"):
            yield from _review_inputs(
                args["preview_name"],
                root,
                completed=current_turn and result is not None and result.status == "success",
            )
        if tool == "ReadSkillFile":
            name, path = args.get("name"), args.get("path")
            yield (None, path, name) if isinstance(name, str) and isinstance(path, str) else None
            return
        if tool in {"Grep", "Glob"} and "path" not in args:
            yield root, ".", None
        if tool == "BuildPresentation":
            inputs = [args.get("template"), args.get("pages_dir")]
            if isinstance(args.get("sources"), list):
                inputs.extend(args["sources"])
            for path in inputs:
                if path:
                    yield (root, path, None) if isinstance(path, str) else None
        if tool == "CompareDocuments":
            for key in ("before", "after"):
                path = args.get(key)
                yield (root, path, None) if isinstance(path, str) else None
    recorded = inherited.get(call.get("id", ""))
    for path in _paths(call):
        if path == recorded:
            continue
        if tool == "ViewImage" and WorkspaceScope.preview_name(path):
            yield _image_input(root, path, result)
        else:
            yield _file_input(root, path)


def _permitted(scope: WorkspaceScope, ref: _Input) -> bool:
    if ref is None:
        return False
    root, path, skill = ref
    if skill is None and (root == _PREVIEW or WorkspaceScope.preview_name(path)):
        if scope.preview_reference is None:
            return False
        try:
            scope.preview_reference(path)
            return True
        except (OSError, ValueError, RuntimeError):
            return False
    if skill is None:
        return _allowed(scope, path, root) is not None
    if not scope.skill_reference:
        return False
    try:
        scope.skill_reference(skill, path)
        return True
    except (OSError, ValueError, RuntimeError):
        return False


def _is_summary(message: Any) -> bool:
    return (
        isinstance(message, HumanMessage) and not starts_a_turn(message) and not is_steer(message)
    )


def _turns(messages: list[Any]) -> Iterator[list[Any]]:
    start = 0
    for i, message in enumerate(messages):
        if i and starts_a_turn(message):
            yield messages[start:i]
            start = i
    if messages:
        yield messages[start:]


def _slide_picture_inputs(result: ToolMessage | None) -> Iterator[_Input]:
    if result is None or not isinstance(result.content, list):
        return
    value = tool_result_value(result.content)
    if not isinstance(value, dict) or not value.get("pictures"):
        return
    names = value.get("preview_paths")
    if not isinstance(names, list) or not names:
        yield None
        return
    for name in names:
        yield (_PREVIEW, name, None) if isinstance(name, str) else None


def _rejected(message: Any) -> bool:
    if not isinstance(message, ToolMessage) or message.status != "error":
        return False
    meta = get_notification_metadata(message)
    return bool(meta and meta.get("data", {}).get("decision") == "reject")


def _viewed_image(call: dict[str, Any], result: ToolMessage | None, scope: WorkspaceScope) -> bool:
    """Use ViewImage's own turn-, root- and agent-bound permission for this result only."""
    if result is None or result.status != "success" or not isinstance(result.content, list):
        return False
    args = call.get("args")
    path = args.get("path") if isinstance(args, dict) and set(args) == {"path"} else None
    if not isinstance(path, str) or not Path(path).is_absolute():
        return False
    note = tool_result_value(result.content)
    if not isinstance(note, dict) or not note.get("pictures") or note.get("path") != path:
        return False
    try:
        return scope.resolve(path, image=True) == Path(path)
    except (OSError, ValueError, RuntimeError):
        return False


def _inputs(
    turn: list[Any],
    image_scope: WorkspaceScope | None = None,
    declined_writes: list[_Input] | None = None,
) -> Iterator[_Input]:
    first = turn[0]
    root = first.response_metadata.get("coscribe_root") if isinstance(first, HumanMessage) else None
    for message in turn:
        if not isinstance(message, HumanMessage):
            continue
        text = extract_text(message.content)
        if message.additional_kwargs.get("lc_source") == "summarization" or text.startswith(
            "[Earlier conversation compacted to save context.]"
        ):
            for ref in message.response_metadata.get(_INPUTS, [None]):
                yield (ref[0], ref[1], ref[2]) if ref else None
        else:
            if opened := message.response_metadata.get("coscribe_open_file"):
                yield _file_input(root, opened["path"])
            for path in split_attached_files(text)[1]:
                yield _file_input(root, path)
    # A failed read contributed no file contents. A rejected approval still
    # carries the original edit arguments in the model's call.
    failed = {
        m.tool_call_id
        for m in turn
        if isinstance(m, ToolMessage) and m.status == "error" and not _rejected(m)
    }
    calls = (
        call for m in turn for call in getattr(m, "tool_calls", []) if call.get("id") not in failed
    )
    inherited = {
        m.tool_call_id: m.response_metadata[_INHERITED]
        for m in turn
        if isinstance(m, ToolMessage) and _INHERITED in m.response_metadata
    }
    results = {m.tool_call_id: m for m in turn if isinstance(m, ToolMessage)}
    for wrapped in calls:
        call = _called_tool(wrapped)
        result = results.get(call.get("id", ""))
        if (
            image_scope is not None
            and call.get("name") == "ViewImage"
            and root == str(image_scope.root)
            and _viewed_image(call, result, image_scope)
        ):
            continue
        refs = _call_inputs(call, root, inherited, result, current_turn=image_scope is not None)
        if declined_writes is not None and call.get("name") == "Write" and _rejected(result):
            declined_writes.extend(refs)
        else:
            yield from refs
        if call.get("name") == "PreviewSlides":
            yield from _slide_picture_inputs(result)


_DECLINED = "A tool call was declined. Do not retry it."


def _visible_turn(
    turn: list[Any], scope: WorkspaceScope, *, for_model: bool, latest: bool
) -> list[Any]:
    images = scope if for_model and latest and starts_a_turn(turn[0]) else None
    first = turn[0]
    declined: list[_Input] | None = [] if images is not None else None
    if all(_permitted(scope, ref) for ref in _inputs(turn, images, declined)):
        if not declined or all(_permitted(scope, ref) for ref in declined):
            return turn
        # The write never ran. Keep the checked request without replaying
        # the declined arguments, which may themselves contain draft text.
        request = extract_text(first.content)
        return [first.model_copy(update={"content": f"{request}\n{_DECLINED}"})]
    if not isinstance(first, HumanMessage):
        return []
    if not starts_a_turn(first):
        # Keep the paging marker without disclosing any summary or open-task text.
        return [
            HumanMessage(
                "[Earlier conversation compacted to save context.]",
                id=first.id,
                additional_kwargs=first.additional_kwargs,
            )
        ]
    root = first.response_metadata.get("coscribe_root")
    kept = [
        p for p in split_attached_files(extract_text(first.content))[1] if _allowed(scope, p, root)
    ]
    # Tool results, image blocks and the answer may all quote the revoked input. Keep
    # one user position so that an edit in a later visible turn still targets its own turn.
    notice = "[Folder access changed]"
    if for_model and any(_rejected(m) for m in turn):
        notice += f"\n{_DECLINED}"
    if kept:
        notice += f"\n{attached_files_note(kept)}"
    metadata = dict(first.response_metadata)
    metadata.pop("coscribe_open_file", None)
    return [HumanMessage(notice, id=first.id, response_metadata=metadata)]


@dataclass(frozen=True)
class Transcript:
    """One epoch. Only the owning conversation sees the tool results and raw messages."""

    messages: list[Any]
    updated_at: str | None = None

    def visible(self, scope: WorkspaceScope | None, *, for_model: bool = False) -> Transcript:
        if scope is None:
            return Transcript([], self.updated_at)
        visible = [
            m
            for turn in _turns(self.messages)
            for m in _visible_turn(
                turn, scope, for_model=for_model, latest=turn[-1] is self.messages[-1]
            )
        ]
        return Transcript(visible, self.updated_at)

    @cached_property
    def entries(self) -> list[dict[str, Any]]:
        """Replay in order, including each completed tool outcome at its call site."""
        # Pending calls have no result. Preserve the existing replay rules for errors,
        # renamed tools and compaction without serializing every thread for the sidebar.
        return serialize_history_for_ws_lg(self.messages)

    @property
    def preview(self) -> str:
        for message in self.messages:
            if getattr(message, "type", None) != "human":
                continue
            text = extract_text(message.content)
            if message.additional_kwargs.get("lc_source") == "summarization" or text.startswith(
                "[Earlier conversation compacted to save context.]"
            ):
                continue
            return strip_mode_note(text)
        return ""


@dataclass(frozen=True)
class StoredPage:
    """A scoped display slice. Offsets count saved messages before visibility filtering."""

    transcript: Transcript
    checkpoint_id: str
    start: int
    stop: int
    total: int

    @property
    def has_more(self) -> bool:
        return self.start > 0


class CheckpointConversations:
    FullHistoryRequired = FullHistoryRequired
    open = staticmethod(open_checkpointer)
    prune = staticmethod(prune_superseded_checkpoints)
    bound = staticmethod(bound_thread)
    short_of_start = staticmethod(short_of_start)
    # When a tool result's call began, None for one saved before calls were timed.
    called_at = staticmethod(tool_called_at)

    def __init__(
        self, checkpointer: Any, scope_for: Callable[[str], WorkspaceScope | None] | None = None
    ) -> None:
        self._scope_for = scope_for
        self._checkpointer = checkpointer

    @staticmethod
    def chat_generation(state_dir: Path, thread_id: str) -> str | None:
        """The message log UUID survives edits and compaction, but never thread ID reuse."""
        stamp = CheckpointConversations._chat_stamp(state_dir, thread_id)
        return stamp[0] if stamp else None

    @staticmethod
    def _chat_stamp(state_dir: Path, thread_id: str) -> tuple[str, str] | None:
        database = state_dir.resolve() / "chats" / "runtime_lg_checkpoints.sqlite"
        if database.resolve() != database or not database.is_file():
            return None
        try:
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
                row = db.execute(
                    "SELECT files.name,checkpoint_id FROM files "
                    "JOIN checkpoints ON thread=thread_id "
                    "WHERE thread_id=? AND checkpoint_ns='' ORDER BY checkpoint_id DESC LIMIT 1",
                    (thread_id,),
                ).fetchone()
        except sqlite3.Error:
            return None
        if (
            not row
            or not isinstance(row[0], str)
            or not re.fullmatch(r"[\w-]+-[a-f0-9]{32}\.jsonl", row[0])
        ):
            return None
        return row[0], row[1]

    async def thread_ids(self) -> list[str]:
        # Same setup the sidebar listing does: a fresh database has no tables yet.
        await self._checkpointer.setup()
        cursor = await self._checkpointer.conn.execute(
            "SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id"
        )
        ids = [row[0] for row in await cursor.fetchall()]
        return [i for i in ids if isinstance(i, str) and not i.startswith(SCHEDULED_THREAD_PREFIX)]

    async def prune_stored(self) -> int:
        # Workflow children ("~" in the ID) replay older checkpoints like their parent runs.
        chats = [i for i in await self.thread_ids() if "~" not in i]
        return await prune_all(self._checkpointer, chats)

    @staticmethod
    def transcript_scope(
        settings: Settings, thread_id: str, root: Path, extra: list[Path]
    ) -> WorkspaceScope | None:
        def skill_reference(name: str, path: str) -> Path:
            skills = all_skills(settings.skills_dir, state_dir=settings.state_dir, create=False)
            skill = skills.lookup().get(name)
            if skill:
                return skill.reference(path)
            raise PermissionError("Skill unavailable")

        try:
            if not root.is_dir():
                return None
            grants = Environments(settings.state_dir).thread_folders(thread_id)
            output = script_output_dir(settings.state_dir, thread_id)
            scope = WorkspaceScope(
                root,
                extra_readable=[*extra, *grants, settings.skills_dir, output],
                create_root=False,
                skill_reference=skill_reference,
            )
            scope.preview_generation = lambda owner: (
                CheckpointConversations.chat_generation(settings.state_dir, owner)
                if owner == thread_id
                else None
            )
            scope.preview_reference = lambda name: tools.document_files.check_preview(
                settings.state_dir, name, lambda owner: scope if owner == thread_id else None
            )
            return scope
        except (OSError, RuntimeError, ValueError):
            return None

    @staticmethod
    def fork_outputs(messages: list[Any], state_dir: Path, source: str) -> list[Any]:
        """Keep provenance on the copied result only. A fork never gains filesystem
        access to the source thread or any of its future output."""
        folder = script_output_dir(state_dir, source).resolve()
        outputs: dict[str, str] = {}
        copied = []
        for message in messages:
            for call in getattr(message, "tool_calls", []):
                if current_tool_name(call["name"]) not in {"Read", "Grep", "Glob"}:
                    continue
                path = call["args"].get("path")
                if not isinstance(path, str) or not Path(path).is_absolute():
                    continue
                try:
                    location = Path(path).resolve()
                except (OSError, ValueError, RuntimeError):
                    continue
                if location == folder or location.parent == folder:
                    outputs[call["id"]] = path
            if isinstance(message, ToolMessage) and message.status == "success":
                original = outputs.pop(message.tool_call_id, None)
                if original:
                    metadata = {**message.response_metadata, _INHERITED: original}
                    message = message.model_copy(update={"response_metadata": metadata})
            copied.append(message)
        return copied

    @staticmethod
    def summary_metadata(messages: list[Any]) -> dict[str, Any]:
        """Retain references across repeated compactions, never tool payloads."""
        return {
            _INPUTS: list(dict.fromkeys(ref for turn in _turns(messages) for ref in _inputs(turn)))
        }

    @staticmethod
    def approval_check(
        messages: list[Any], name: str, args: dict[str, Any]
    ) -> Callable[[WorkspaceScope | None], bool] | None:
        """Keep only the pending turn's input references for later response checks."""
        turn = next(
            (messages[i:] for i in range(len(messages) - 1, -1, -1) if starts_a_turn(messages[i])),
            messages,
        )
        root = (
            turn[0].response_metadata.get("coscribe_root")
            if turn and isinstance(turn[0], HumanMessage)
            else None
        )
        direct = list(_call_inputs({"name": name, "args": args}, root, {}, None))
        refs = [*(_inputs(turn) if turn else []), *direct]
        if not refs:
            return None

        def allowed(scope: WorkspaceScope | None) -> bool:
            if scope is None or not all(_permitted(scope, ref) for ref in refs):
                return False
            # A pending edit will resolve its relative name in the live root.
            # Access to the old root as an extra folder cannot redirect that edit.
            return all(
                _allowed(scope, ref[1], root) == _allowed(scope, ref[1], None)
                for ref in direct
                if ref and root and ref[0] == root and ref[2] is None
            )

        return allowed

    @staticmethod
    def visible_messages(
        messages: list[Any], scope: WorkspaceScope | None, *, for_model: bool = False
    ) -> list[Any]:
        return Transcript(messages).visible(scope, for_model=for_model).messages

    @staticmethod
    def from_snapshot(snapshot: Any) -> Transcript:
        return Transcript(list((snapshot.values or {}).get("messages", [])))

    @classmethod
    async def current(cls, graph: Any, config: dict[str, Any]) -> Transcript:
        """Use the conversation's existing graph reader, including its pending writes."""
        return cls.from_snapshot(await graph.aget_state(config))

    async def stored_pages(self, thread_id: str, *, limit: int) -> AsyncGenerator[StoredPage]:
        """Newest complete turns first, resolving current access on each request.

        For display only. Recovery, model input and edits still require the full graph.
        On FullHistoryRequired discard this view and reload through the full reader.
        """
        saver = self._checkpointer
        if not isinstance(saver, ChatSaver) or self._scope_for is None:
            raise self.FullHistoryRequired
        async for page in saver.current_pages(thread_id, limit):
            visible = Transcript(page.messages, page.updated_at).visible(self._scope_for(thread_id))
            yield StoredPage(visible, page.checkpoint_id, page.start, page.stop, page.total)

    async def read(self, thread_id: str) -> Transcript | None:
        """Read a stored thread without opening a session or constructing a graph."""
        try:
            config = {"configurable": {"thread_id": thread_id}}
            checkpoint = await self._checkpointer.aget_tuple(config)
        except UnreadableChat:
            # The sidebar still has the id for deletion. Opening a chat reads the graph directly.
            return None
        if checkpoint is None:
            return None
        data = checkpoint.checkpoint
        view = Transcript(list(data["channel_values"].get("messages", [])), data.get("ts"))
        return view.visible(self._scope_for(thread_id)) if self._scope_for else view

    async def _epochs(
        self, thread_id: str, *, require_chain: bool = False
    ) -> AsyncGenerator[list[Any]]:
        """The chat's messages now, then what each compaction folded away, newest first.

        `ConversationHistory._older_epoch` pages a chat back by the same rule. A message taken
        out after a compaction stays out here, also where the archived part still has it."""
        config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
        known: set[Any] = set()
        summary, before = None, None
        while True:
            # Exhausting a one-row read releases the lock that a running chat saves under.
            rows = [r async for r in self._checkpointer.alist(config, before=before, limit=1)]
            if not rows:
                return
            before = rows[0].config
            messages = rows[0].checkpoint["channel_values"].get("messages", [])
            if require_chain and not messages:
                # A clear separates histories even when a later summary is the only survivor.
                return
            ids = {m.id for m in messages}
            if summary is None or (summary not in ids and not ids <= known):
                yield [m for m in messages if m.id not in known]
                if not messages or not _is_summary(messages[0]):
                    return
                summary = messages[0].id
                if require_chain and not summary:
                    return
            known |= ids

    @property
    def retrieval(self) -> MessageRetrieval:
        return MessageRetrieval(self)

    async def _ordered(self, thread_ids: list[str]) -> list[str]:
        saver, among = self._checkpointer, set(thread_ids)
        await saver.setup()
        cursor = await saver.conn.execute(
            "SELECT thread_id FROM checkpoints WHERE checkpoint_ns = '' "
            "GROUP BY thread_id ORDER BY MAX(checkpoint_id) DESC"
        )
        return [i for (i,) in await cursor.fetchall() if i in among]

    async def search(self, query: str, thread_ids: list[str], *, limit: int) -> ChatMatches:
        """The newest match in each of these chats, the chat last used first. It reads the
        computer's own files only."""
        wanted = words(query)

        def look(thread_id: str, messages: list[Any]) -> tuple[str, str, str] | None:
            scope = self._scope_for(thread_id) if self._scope_for else None
            saved = {id(m) for m in messages}
            # The notice in place of a withheld turn is nothing anyone said.
            shown = [m for m in self.visible_messages(messages, scope) if id(m) in saved]
            return newest_match(serialize_history_for_ws_lg(shown), wanted)

        found: list[ChatMatch] = []
        unreadable = 0
        async for thread_id, more in self.retrieval.candidates(thread_ids, query):
            try:
                async for messages in self._epochs(thread_id):
                    if hit := await asyncio.to_thread(look, thread_id, messages):
                        found.append(ChatMatch(thread_id, *hit))
                        break
            except UnreadableChat:
                unreadable += 1
            if len(found) == limit:
                return ChatMatches(found, unreadable, more)
        return ChatMatches(found, unreadable, False)

    def _message_store(self, actor: str) -> MessagingStore | None:
        if not self._scope_for or not isinstance(self._checkpointer, ChatSaver):
            return None
        if not actor or actor.startswith(SCHEDULED_THREAD_PREFIX):
            return None
        return MessagingStore(self._checkpointer.database.parent.parent)

    async def _originals(
        self, store: MessagingStore, actor: str, thread: str
    ) -> list[HistoricalMessage | None]:
        stamp = await asyncio.to_thread(self._chat_stamp, store.state_dir, thread)
        if not stamp:
            return []
        # An ordinary save can race the epoch walk. Retry once from the new
        # checkpoint, never across a deletion and recreation of the same thread.
        try:
            return await self._read_originals(store, actor, thread, stamp)
        except HistoryChanged:
            current = await asyncio.to_thread(self._chat_stamp, store.state_dir, thread)
            if not current or current[0] != stamp[0]:
                return []
            return await self._read_originals(store, actor, thread, current)

    async def _read_originals(
        self, store: MessagingStore, actor: str, thread: str, stamp: tuple[str, str]
    ) -> list[HistoricalMessage | None]:
        generation = stamp[0]
        epochs = [part async for part in self._epochs(thread, require_chain=True)]

        def project() -> list[HistoricalMessage | None]:
            scope = self._scope_for(thread) if self._scope_for else None
            if not scope or store.archived(thread):
                return []
            counts = Counter(m.id for part in epochs for m in part)
            unique = {
                k
                for k, n in counts.items()
                if isinstance(k, str) and k.strip() == k and k and n == 1
            }
            redact = redactor(store.state_dir)
            rows: list[HistoricalMessage | None] = []
            # The current chat's live context is never another source of history.
            for part in reversed(epochs[1:] if thread == actor else epochs):
                for turn in _turns(part):
                    visible = _visible_turn(turn, scope, for_model=False, latest=False)
                    if visible is not turn:
                        # A withheld turn can leave a placeholder carrying the same user ID.
                        rows.append(None)
                    else:
                        rows.extend(original_messages(turn, thread, generation, unique, redact))
            current = self._chat_stamp(store.state_dir, thread)
            if not current or current[0] != generation or store.archived(thread):
                return []
            if current != stamp:
                raise HistoryChanged
            return rows

        return await asyncio.to_thread(project)

    @staticmethod
    def attachments(messages: list[Any], scope: WorkspaceScope) -> dict[str, bool]:
        """Resolve current files in display order, retaining the last message's fork marker."""
        found: dict[str, bool] = {}
        for message in messages:
            if not isinstance(message, HumanMessage):
                continue
            _, files = split_attached_files(extract_text(message.content))
            for path in files:
                resolved = _allowed(scope, path, message.response_metadata.get("coscribe_root"))
                if resolved is not None and resolved.is_file():
                    found[str(resolved)] = bool(
                        message.response_metadata.get("coscribe_forked_activity")
                    )
        return found

    async def transcript(self, thread_id: str) -> ConversationTranscript | None:
        """Keep the text-only view used when a different conversation reads this thread."""
        view = await self.read(thread_id)
        if view is None:
            return None
        messages = []
        for message in view.messages:
            if message.type not in ("human", "ai") or is_plan_check(message):
                continue
            text = extract_text(message.content)
            if message.type == "human":
                text = strip_mode_note(text)
            if text.strip():
                messages.append(("user" if message.type == "human" else "assistant", text))
        return ConversationTranscript(updated_at=view.updated_at or "", messages=messages)
