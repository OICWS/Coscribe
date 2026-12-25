"""Import the original database once. Never let the app see a partial import."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import marshal
import sqlite3
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from pathlib import Path
from sqlite3 import Connection
from typing import cast

from . import checkpoint_store as store
from .chat_store import SCHEMA, ChatSaver, MessageLog, cleanup, discard, restore, same

logger = logging.getLogger(__name__)
__all__ = ["open_chat_store"]


def _copy(
    old: Connection, db: Connection, log: MessageLog, key: tuple[str, str, str], path_column: str
) -> None:
    where = " WHERE thread_id=? AND checkpoint_ns=? AND checkpoint_id=?"
    checkpoint = "SELECT parent_checkpoint_id,type,checkpoint,metadata FROM checkpoints" + where
    pending = f"SELECT task_id,{{}},idx,channel,type,value FROM writes{where} ORDER BY task_id,idx"
    parent, kind, blob, meta = old.execute(checkpoint, key).fetchone()
    cp = log.serde.loads_typed((kind, blob))
    if meta is not None:
        json.loads(meta)
    writes = old.execute(pending.format(path_column), key).fetchall()
    for w in writes:
        log.serde.loads_typed(w[-2:])
    packed = log.store(db, key[0], cp)
    db.execute("INSERT INTO checkpoints VALUES(?,?,?,?,?,?,?)", (*key, parent, *packed, meta))
    db.executemany("INSERT INTO writes VALUES(?,?,?,?,?,?,?,?,?)", [(*key, *w) for w in writes])
    saved = db.execute(checkpoint, key).fetchone()
    copied = db.execute(pending.format("task_path"), key).fetchall()
    reread = restore(db, log.folder, log.serde, key[0], log.serde.loads_typed(saved[1:3]))
    if not same(reread, cp) or (saved[0], saved[3], copied) != (parent, meta, writes):
        raise ValueError("Checkpoint did not round-trip")


def _thread(
    old: Connection, db: Connection, log: MessageLog, thread: str, path_column: str
) -> None:
    # A legacy writer can change even a pending effect while the converter is stopped.
    digest = hashlib.sha256()
    for table in ("checkpoints", "writes"):
        query = f"SELECT * FROM {table} WHERE thread_id=? ORDER BY checkpoint_ns,checkpoint_id"
        for row in old.execute(query, (thread,)):
            digest.update(marshal.dumps(row, 2))
    version = digest.digest()
    cursor = db.execute("SELECT ns,id,version FROM progress WHERE thread=?", (thread,)).fetchone()
    if cursor and cursor[2] != version:
        with db:
            discard(db, thread)
            db.execute("DELETE FROM progress WHERE thread=?", (thread,))
        cursor = None
    keys = old.execute(
        "SELECT checkpoint_ns,checkpoint_id FROM checkpoints WHERE thread_id=? "
        "AND (? IS NULL OR (checkpoint_ns,checkpoint_id)> (?,?)) "
        "ORDER BY checkpoint_ns,checkpoint_id",
        (thread, cursor and cursor[0], *(cursor[:2] if cursor else ("", ""))),
    ).fetchall()
    chat = not thread.startswith("scheduled-") and "~" not in thread

    def ids(cid: str) -> store.Ids:
        row = old.execute(
            "SELECT type,checkpoint FROM checkpoints WHERE thread_id=? "
            "AND checkpoint_ns='' AND checkpoint_id=?",
            (thread, cid),
        ).fetchone()
        return store._ids_of(log.serde.loads_typed(row))

    for i, (ns, cid) in enumerate(keys):
        if store.free_space(log.folder) < store.START_RESERVE:
            raise OSError(f"Chat conversion needs at least {store.START_RESERVE:,} bytes free")
        # Never trim the last two roots or a workflow retry point.
        trim = chat and not ns and i + 2 < len(keys) and not keys[i + 2][0]
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not trim or not store._contained(ids(cid), ids(keys[i + 1][1])):
                _copy(old, db, log, (thread, ns, cid), path_column)
            db.execute("REPLACE INTO progress VALUES(?,?,?,?)", (thread, ns, cid, version))


def _ready(db: Connection) -> bool:
    return bool(db.execute("PRAGMA user_version").fetchone()[0])


def _convert(db: Connection, src: Path, log: MessageLog) -> None:
    with closing(sqlite3.connect(src.resolve().as_uri() + "?mode=rw", uri=True)) as old:
        # A reserved lock excludes old writers and serializes competing converters.
        # No DDL, VACUUM or saver setup may run against this connection.
        try:
            old.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise OSError(f"Cannot lock {src} for conversion: {exc}") from exc
        old.execute("PRAGMA query_only=ON")
        if _ready(db):
            return
        logger.warning("Keeping %s (%d bytes) including deleted chats", src, src.stat().st_size)
        db.execute("CREATE TABLE IF NOT EXISTS progress(thread PRIMARY KEY,ns,id,version)")
        fields = {r[1] for r in old.execute("PRAGMA table_info(writes)")}
        path_column = "task_path" if "task_path" in fields else "''"
        unconverted: list[tuple[str]] = []
        threads = set(old.execute("SELECT DISTINCT thread_id FROM checkpoints"))
        for (thread,) in sorted(threads.union(db.execute("SELECT thread FROM progress"))):
            try:
                _thread(old, db, log, thread, path_column)
            except (OSError, sqlite3.Error):
                raise
            except Exception:  # noqa: BLE001 -- isolate an unreadable original, never show a prefix
                unconverted.append((thread,))
                logger.exception("Cannot convert %s. Kept in %s", thread, src)
                with db:
                    discard(db, thread)
                    db.execute("DELETE FROM progress WHERE thread=?", (thread,))
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.executemany("INSERT INTO unconverted VALUES(?)", unconverted)
            db.execute("DROP TABLE progress")
            db.execute("PRAGMA user_version=1")


def _prepare(saver: ChatSaver, src: Path) -> None:
    folder = saver.database.parent
    saver.log = MessageLog(folder, saver.serde)
    with closing(sqlite3.connect(saver.database)) as db:
        db.executescript(SCHEMA)
        if not _ready(db):
            if src.exists() and src.stat().st_size:
                _convert(db, src, saver.log)
            elif db.execute("PRAGMA table_info(progress)").fetchone():
                raise OSError(f"Cannot resume without the original database at {src}")
            else:
                db.execute("PRAGMA user_version=1")
        with db:
            db.execute("BEGIN IMMEDIATE")
            cleanup(db, folder)
            names = db.execute("SELECT name FROM files UNION SELECT name FROM garbage")
            known = {r[0] for r in names}
            for path in folder.glob("*.jsonl"):
                if path.name not in known:
                    logger.warning("Keeping unindexed chat file %s", path)


@asynccontextmanager
async def open_chat_store(original: Path) -> AsyncIterator[ChatSaver]:
    """Open the store beside its logs. Every host passes the original path on every start."""
    path = original.parent / "chats" / "runtime_lg_checkpoints.sqlite"
    if path.resolve() != original.parent.resolve() / "chats" / path.name or (
        path.exists() and original.exists() and path.samefile(original)
    ):
        raise ValueError("Linked chat database or directory")
    if not path.exists() and original.exists():
        with closing(sqlite3.connect(original.resolve().as_uri() + "?mode=ro", uri=True)) as old:
            pages, free, size = old.execute(
                "SELECT * FROM pragma_page_count, pragma_freelist_count, pragma_page_size"
            ).fetchone()
        needed = store.START_RESERVE + (pages - free) * size
        if store.free_space(original) < needed:
            raise OSError(f"Chat conversion needs {needed:,} bytes free on {original.parent}")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    async with ChatSaver.from_conn_string(str(path)) as opened:
        saver = cast(ChatSaver, opened)
        saver.path = saver.database = path
        await saver.setup()
        await saver.conn.execute(f"PRAGMA journal_size_limit = {store.WAL_LIMIT}")
        await asyncio.to_thread(_prepare, saver, original)
        # Reuse one reader across the sidebar's short lookups. On cancellation finish
        # outstanding reads before closing their connection.
        with (
            closing(sqlite3.connect(path, check_same_thread=False)) as reader,
            ThreadPoolExecutor(max_workers=1) as reads,
        ):
            saver.reader, saver.reads = reader, reads
            yield saver
