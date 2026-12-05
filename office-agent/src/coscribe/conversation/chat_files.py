"""The files a conversation brought into being, offered for the Recycle Bin when the conversation
is deleted: what it created and what was uploaded into it.

A workspace is the person's own folder, so a file is offered only when nothing says it is
anyone else's: the conversation created it (an edit of a file that was there is not), or it is
an upload under `.coscribe/uploads/` (decision 0044; a workspace file mentioned in a message is
not), no other conversation touched it, and it has not changed since the conversation last ran."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from langchain_core.messages import ToolMessage

from ..runtime import ToolMetadata
from ..tools import WorkspaceScope
from .activity import summarize_activity
from .artifacts import ArtifactRegistry

if TYPE_CHECKING:
    from .session import ChatSessionLG

CREATED = "created"
UPLOADED = "uploaded"
# File times and checkpoint times come from different clocks' rounding.
_SLACK = timedelta(seconds=2)


def file_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def touched_files(activity: dict[str, Any]) -> set[str]:
    """Every file a conversation created, changed, read or was given."""
    return {
        file_key(f["absolute_path"])
        for kind in ("outputs", "references", "attachments")
        for f in activity.get(kind, [])
    }


async def conversation_activity(
    checkpointer: Any, thread_id: str, catalog: dict[str, ToolMetadata], scope: WorkspaceScope
) -> tuple[dict[str, Any], datetime, datetime] | None:
    """The conversation's activity, when it began and when it last ran; None when it has none."""
    cursor = await checkpointer.conn.execute(
        "SELECT MIN(checkpoint_id), MAX(checkpoint_id) FROM checkpoints"
        " WHERE thread_id = ? AND checkpoint_ns = ''",
        (thread_id,),
    )
    row = await cursor.fetchone()
    if row is None or row[0] is None:
        return None
    first, last = [
        await checkpointer.aget_tuple(
            {"configurable": {"thread_id": thread_id, "checkpoint_ns": "", "checkpoint_id": i}}
        )
        for i in row
    ]
    messages = list(last.checkpoint["channel_values"].get("messages", []))
    activity = summarize_activity(messages, catalog, scope)
    activity["not_created"] = _reported_not_created(messages, scope)
    return activity, _when(first.checkpoint), _when(last.checkpoint)


def _reported_not_created(messages: list[Any], scope: WorkspaceScope) -> set[str]:
    """The files a script or a download reported writing without reporting creating them: the
    activity panel counts a first write as made, and these may have been the person's."""
    found: set[str] = set()
    for message in messages:
        if not isinstance(message, ToolMessage) or not isinstance(message.content, str):
            continue
        try:
            result = json.loads(message.content)
        except ValueError:
            continue
        written = result.get("files_written") if isinstance(result, dict) else None
        if not isinstance(written, list):
            continue
        created = result.get("files_created")
        made = set(created) if isinstance(created, list) else set()
        for path in written:
            if isinstance(path, str) and path not in made:
                try:
                    found.add(file_key(str(scope.resolve(path))))
                except (PermissionError, OSError, ValueError):
                    continue
    return found


async def named_elsewhere(checkpointer: Any, thread_id: str, names: set[str]) -> set[str]:
    """Which of `names` another conversation's stored messages mention, at any time: a
    conversation compacted since keeps its old messages in the store, not in its history."""
    if not names:
        return set()
    wanted = {name: name.encode("utf-8") for name in names}
    found: set[str] = set()
    cursor = await checkpointer.conn.execute(
        "SELECT value FROM writes WHERE thread_id != ? AND channel = 'messages'", (thread_id,)
    )
    async for (value,) in cursor:
        data = bytes(value) if value is not None else b""
        found.update(name for name, raw in wanted.items() if name not in found and raw in data)
        if len(found) == len(wanted):
            break
    return found


def _when(checkpoint: dict[str, Any]) -> datetime:
    # Checkpoint times are UTC; a file's times are compared in local time.
    return datetime.fromisoformat(checkpoint["ts"]).astimezone().replace(tzinfo=None)


def own_files(
    activity: dict[str, Any],
    *,
    started: datetime,
    last_run: datetime,
    elsewhere: set[str],
) -> list[dict[str, Any]]:
    """The files that are this conversation's alone; `elsewhere` holds `file_key`s of files
    another conversation touched or registered."""
    candidates = [
        *((CREATED, f) for f in activity["outputs"] if f["action"] == CREATED),
        *((UPLOADED, f) for f in activity["attachments"] if _is_upload(f["path"])),
    ]
    found: dict[str, dict[str, Any]] = {}
    for origin, file in candidates:
        key = file_key(file["absolute_path"])
        if key in found or key in elsewhere or not file["exists"] or file.get("inherited"):
            continue
        path = Path(file["absolute_path"])
        if not _unchanged_since(path, last_run):
            continue
        # A first write is counted as made, though a script may have rewritten a file that was
        # there: it must say it created the file, and on Windows the file be younger than the
        # conversation.
        if origin == CREATED and (
            key in activity.get("not_created", set()) or not _born_after(path, started)
        ):
            continue
        found[key] = {
            "path": file["path"],
            "absolute_path": file["absolute_path"],
            "name": file["name"],
            "origin": origin,
        }
    return list(found.values())


def _is_upload(relative: str) -> bool:
    return Path(relative.replace("\\", "/")).parts[:2] == (".coscribe", "uploads")


def _unchanged_since(path: Path, last_run: datetime) -> bool:
    try:
        modified = datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return False
    return modified <= last_run + _SLACK


def _born_after(path: Path, started: datetime) -> bool:
    try:
        info = path.stat()
    except OSError:
        return False
    # Windows keeps a file's creation time in st_ctime; elsewhere only some systems keep one.
    born = info.st_ctime if sys.platform == "win32" else getattr(info, "st_birthtime", None)
    return born is None or datetime.fromtimestamp(born) >= started - _SLACK


class ChatFiles:
    """A conversation's own files, read for the delete dialog and moved by the delete."""

    def __init__(
        self,
        registry: ArtifactRegistry,
        scope_of: Callable[[str], WorkspaceScope],
        sessions: Mapping[str, ChatSessionLG],
        checkpointer_holder: dict[str, Any],
    ) -> None:
        self._registry = registry
        self._scope_of = scope_of
        self._sessions = sessions
        self._checkpointer_holder = checkpointer_holder
        # Per conversation, the files it touched as of its newest checkpoint: every delete reads
        # all the others, and most of them have not moved on since the last one.
        self._touched: dict[str, tuple[str, set[str]]] = {}

    async def of(self, thread_id: str) -> list[dict[str, Any]]:
        checkpointer = self._checkpointer_holder["checkpointer"]
        await checkpointer.setup()
        # Which tools write a file is known to the sessions; one of them is enough, and a read
        # must not start one.
        session = next(iter(self._sessions.values()), None)
        if session is None:
            return []
        catalog = session.tool_catalog()
        found = await conversation_activity(
            checkpointer, thread_id, catalog, self._scope_of(thread_id)
        )
        if found is None:
            return []
        activity, started, last_run = found
        elsewhere = await self._elsewhere(thread_id, catalog)
        elsewhere.update(
            file_key(e["location"]) for e in self._registry.entries() if e["thread_id"] != thread_id
        )
        candidates = own_files(activity, started=started, last_run=last_run, elsewhere=elsewhere)
        named = await named_elsewhere(checkpointer, thread_id, {f["name"] for f in candidates})
        return [f for f in candidates if f["name"] not in named]

    async def _elsewhere(self, thread_id: str, catalog: dict[str, Any]) -> set[str]:
        checkpointer = self._checkpointer_holder["checkpointer"]
        cursor = await checkpointer.conn.execute(
            "SELECT thread_id, MAX(checkpoint_id) FROM checkpoints GROUP BY thread_id"
        )
        touched: set[str] = set()
        for other, latest in await cursor.fetchall():
            if other == thread_id:
                continue
            cached = self._touched.get(other)
            if cached is None or cached[0] != latest:
                found = await conversation_activity(
                    checkpointer, other, catalog, self._scope_of(other)
                )
                cached = (latest, touched_files(found[0]) if found else set())
                self._touched[other] = cached
            touched |= cached[1]
        return touched

    async def trash(self, thread_id: str) -> list[str]:
        """Moves the conversation's own files to the Recycle Bin; returns the paths that went. A
        file that can't be moved stays, and the conversation is deleted all the same."""
        moved: list[str] = []
        for file in await self.of(thread_id):
            location = file["absolute_path"]
            try:
                await asyncio.to_thread(_trash_one, location)
            except OSError:
                continue
            moved.append(location)
        gone = {file_key(m) for m in moved}
        for entry in self._registry.entries():
            if file_key(entry["location"]) in gone:
                self._registry.remove(entry["id"])
        return moved


def _trash_one(location: str) -> None:
    # Not `trash_file`: a deck's pages and a Doc's side folder were not checked one by one, and
    # may hold the person's own files or another conversation's.
    from send2trash import send2trash

    send2trash(location)
