"""One admission for interactive deletes, pruned runs and startup reconciliation."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .. import chat_cleanup, file_history
from ..config import Settings
from ..conversation import ArtifactRegistry, ChatSessionLG, ThreadMetaStore
from ..runtime import ToolMetadata
from ..thread_paths import is_thread_id
from ..tools import (
    SCHEDULED_THREAD_PREFIX,
    BackgroundTaskStore,
    ScheduledTriggerStore,
    SubAgentTaskStore,
)
from .thread_files import ThreadFiles

Prepare = Callable[[], Awaitable[None]]
_ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RuntimeError)


def _busy(root: Path, chat: str) -> bool:
    if chat.startswith(SCHEDULED_THREAD_PREFIX) and any(
        run.thread_id == chat.partition("~")[0] and run.status == "running"
        for task in ScheduledTriggerStore(root).list_all()
        for run in task.runs
    ):
        return True
    # Listing through a task store can settle and write an orphan. Admission only reads.
    for store in (BackgroundTaskStore(root), SubAgentTaskStore(root)):
        if not store.root.exists():
            continue
        for path in store.root.iterdir():
            if path.suffix == ".json":
                row = json.loads(path.read_text(encoding="utf-8"))
                if row["thread_id"] == chat and row["status"] in {"running", "needs_approval"}:
                    return True
    return False


def _complete(settings: Settings, r: chat_cleanup.Receipt) -> None:
    root = settings.state_dir
    path = chat_cleanup.database(root)
    if not is_thread_id(r.chat) or path.resolve() != path or not r.valid():
        raise OSError("Unverified chat")
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        if not db.execute(
            "SELECT 1 FROM chat_cleanup WHERE chat=? AND generation=? "
            "AND workspace=? AND artifacts=? AND step=?",
            (r.chat, r.generation, r.workspace, r.artifacts, r.step),
        ).fetchone():
            raise OSError("Deletion receipt changed")
        if db.execute(
            "SELECT 1 FROM checkpoints WHERE thread_id=? UNION SELECT 1 FROM files WHERE thread=?",
            (r.chat, r.chat),
        ).fetchone():
            current = chat_cleanup.stamp(db, r.chat)
            if not current or current[0] == r.generation:
                raise OSError("Conversation identity changed")
            # A live replacement owns all sidecars keyed only by the chat ID.
            file_history.delete(root, r.chat, r.generation)
            r.advance(db, 4, done=True)
            return
        if r.step < 1:
            ArtifactRegistry(root).complete_retention(settings, r)
            r.advance(db, 1)
        if r.step < 2:
            ToolMetadata.delete_effects(root, r.chat)
            r.advance(db, 2)
        if r.step < 3:
            ThreadFiles(settings).delete(r.chat)
            ThreadMetaStore(root).delete(r.chat)
            r.advance(db, 3)
        file_history.delete(root, r.chat, r.generation)
        r.advance(db, 4, done=True)


def recover(settings: Settings, chat: str | None = None) -> bool:
    found = False
    for receipt in chat_cleanup.pending(settings.state_dir):
        if chat is not None and receipt.chat != chat:
            continue
        try:
            current = chat_cleanup.generation(settings.state_dir, receipt.chat)
            _complete(settings, receipt)
            found |= current is None
        except _ERRORS:
            if chat is not None:
                raise
    return found


async def before_open(settings: Settings, chat: str) -> None:
    try:
        await asyncio.to_thread(recover, settings, chat)
    except _ERRORS as exc:
        raise HTTPException(409, "Chat cleanup is pending.") from exc


async def _commit(settings: Settings, saver: Any, chat: str, prepare: Prepare | None) -> bool:
    root = settings.state_dir
    if reason := await asyncio.to_thread(file_history.deletion_blocker, root, chat):
        raise HTTPException(409, reason)
    if await asyncio.to_thread(_busy, root, chat):
        raise HTTPException(409, "Wait for background work to finish.")
    if await asyncio.to_thread(recover, settings, chat):
        return True
    await saver.setup()
    cursor = await saver.conn.execute(
        "SELECT max(checkpoint_id) FROM checkpoints WHERE thread_id=? AND checkpoint_ns=''", (chat,)
    )
    checkpoint = (await cursor.fetchone())[0]
    if not checkpoint:
        return False
    registry = ArtifactRegistry(root)
    if not await asyncio.to_thread(registry.producer, chat):
        raise HTTPException(409, "Conversation generation unavailable.")
    if prepare:
        await prepare()
    receipt = await asyncio.to_thread(registry.receipt, chat)
    await saver.adelete_thread(chat, receipt, checkpoint)
    await asyncio.to_thread(_complete, settings, receipt)
    return True


async def delete_chat(
    settings: Settings,
    saver: Any,
    sessions: dict[str, ChatSessionLG],
    chat: str,
    prepare: Prepare | None,
) -> bool:
    root = settings.state_dir
    session = sessions.get(chat)
    if session:
        await session.stop_and_wait()
        if session.turn_running or session._turn_lock.locked():
            raise HTTPException(409, "Wait for the current turn to stop.")
    try:
        file_history.begin_delete(root, chat)
    except OSError as exc:
        raise HTTPException(409, "Wait for file work to finish.") from exc
    if session:
        session._turn_lock.closing = True
    deleted = False
    try:
        deleted = await _commit(settings, saver, chat, prepare)
        return deleted
    except _ERRORS as exc:
        deleted = chat in file_history.pending_deletions(root)
        raise HTTPException(503, "Deletion incomplete. Retry deletion.") from exc
    finally:
        if deleted:
            sessions.pop(chat, None)
        elif session:
            session._turn_lock.closing = False
        file_history.end_delete(root, chat, deleted)


async def finish_delete(
    settings: Settings,
    saver: Any,
    sessions: dict[str, ChatSessionLG],
    chat: str,
    prepare: Prepare | None,
) -> bool:
    # A disconnected client cannot release admission while a worker thread still commits.
    work = asyncio.create_task(delete_chat(settings, saver, sessions, chat, prepare))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        await work
        raise
