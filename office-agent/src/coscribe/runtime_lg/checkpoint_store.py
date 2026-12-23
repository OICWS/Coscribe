"""The conversation checkpoint database: kept bounded and kept off a full disk (Bug 51).

Every LangGraph checkpoint stores the conversation's whole message list. Keeping each
step makes the file grow with the square of a conversation's length: one long turn
reached about 41 GB. Within one compaction epoch messages are only appended, so a
checkpoint whose message IDs all appear in the next one adds nothing paging back can
show. Kept always: the latest checkpoint, its parent, and their pending writes (an open
approval or an interrupted run resumes from them), and the last checkpoint before each
removal (/compact, /clear, edit, rewind), where `ConversationHistory` finds an earlier
epoch. Scheduled and workflow runs retry from older checkpoints, so only threads a chat
session marks bounded are pruned.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sqlite3
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

logger = logging.getLogger(__name__)

MiB = 1024 * 1024
# A turn needs room for its own checkpoints; below this none starts.
START_RESERVE = 1024 * MiB
# Below this a running chat is stopped; other runs fail their next write.
STOP_RESERVE = 512 * MiB
# SQLite keeps a WAL at its largest size until told otherwise.
WAL_LIMIT = 64 * MiB
# Compact on open only when this much of the file is free pages.
COMPACT_WASTE = 256 * MiB
_SQL_VARIABLES = 500

Ids = frozenset[str] | None


class LowDiskSpace(OSError):
    def __init__(self, free: int) -> None:
        super().__init__(f"Only {format_size(free)} free on the disk that holds Coscribe's data.")
        self.free = free


def format_size(size: int) -> str:
    return f"{size / 1024**3:.1f} GB" if size >= 1024**3 else f"{size // MiB} MB"


def free_space(path: Path) -> int:
    return shutil.disk_usage(path if path.is_dir() else path.parent).free


def _ids_of(checkpoint: Any) -> Ids:
    """None when this checkpoint can't be proved redundant, so it is kept."""
    messages = checkpoint.get("channel_values", {}).get("messages")
    if not isinstance(messages, list):
        return None
    ids = [getattr(m, "id", None) for m in messages]
    if not all(isinstance(i, str) for i in ids):
        return None
    return frozenset(ids)  # type: ignore[arg-type]


def _decoded_ids(saver: AsyncSqliteSaver, type_: str, blob: bytes) -> Ids:
    return _ids_of(saver.serde.loads_typed((type_, blob)))


def _contained(old: Ids, new: Ids) -> bool:
    return old is not None and new is not None and old <= new


class BoundedSqliteSaver(AsyncSqliteSaver):
    """Drops a bounded thread's superseded checkpoints as they are written, and stops
    writing before the disk fills."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.path: Path | None = None
        self._bounded: dict[str, Callable[[int], None] | None] = {}
        # Per bounded thread, the two newest checkpoints written by this process.
        self._recent: dict[str, list[tuple[str, Ids]]] = {}

    def bound(self, thread_id: str, on_low_space: Callable[[int], None] | None = None) -> None:
        self._bounded[thread_id] = on_low_space

    def _check_space(self, thread_id: str) -> None:
        if self.path is None:
            return
        free = free_space(self.path)
        if free >= STOP_RESERVE:
            return
        stop = self._bounded.get(thread_id)
        if stop is None or free < STOP_RESERVE // 4:
            raise LowDiskSpace(free)
        stop(free)

    async def aput(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        thread_id = str(config["configurable"]["thread_id"])
        self._check_space(thread_id)
        saved = await super().aput(config, checkpoint, metadata, new_versions)
        if thread_id in self._bounded and config["configurable"].get("checkpoint_ns", "") == "":
            recent = self._recent.setdefault(thread_id, [])
            recent.append((checkpoint["id"], _ids_of(checkpoint)))
            if len(recent) == 3:
                (old, old_ids), (_, parent_ids), _ = recent
                del recent[0]
                if _contained(old_ids, parent_ids):
                    await _delete_checkpoints(self, thread_id, [old])
        return saved

    async def aput_writes(
        self, config: Any, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = ""
    ) -> None:
        self._check_space(str(config["configurable"]["thread_id"]))
        await super().aput_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self._recent.pop(thread_id, None)
        await super().adelete_thread(thread_id)


async def _delete_checkpoints(
    saver: AsyncSqliteSaver, thread_id: str, checkpoint_ids: list[str]
) -> None:
    async with saver.lock:
        for start in range(0, len(checkpoint_ids), _SQL_VARIABLES):
            chunk = checkpoint_ids[start : start + _SQL_VARIABLES]
            marks = ",".join("?" * len(chunk))
            for table in ("writes", "checkpoints"):
                await saver.conn.execute(
                    f"DELETE FROM {table} WHERE thread_id = ? AND checkpoint_ns = '' "  # noqa: S608
                    f"AND checkpoint_id IN ({marks})",
                    (thread_id, *chunk),
                )
        await saver.conn.commit()


def short_of_start(saver: Any) -> int | None:
    """The free space on the database's disk when it is too little to start a turn."""
    path = getattr(saver, "path", None)
    if path is None:
        return None
    free = free_space(path)
    return free if free < START_RESERVE else None


def bound_thread(saver: Any, thread_id: str, on_low_space: Callable[[int], None]) -> None:
    if isinstance(saver, BoundedSqliteSaver):
        saver.bound(thread_id, on_low_space)


async def prune_superseded_checkpoints(saver: Any, thread_id: str) -> int:
    """Delete what a bounded thread no longer needs (see the module docstring), including
    what was written before this process bounded it. Returns how many checkpoints went."""
    if not isinstance(saver, AsyncSqliteSaver):
        return 0
    await saver.setup()
    async with (
        saver.lock,
        saver.conn.execute(
            "SELECT checkpoint_id FROM checkpoints WHERE thread_id = ? AND checkpoint_ns = '' "
            "ORDER BY checkpoint_id",
            (thread_id,),
        ) as cur,
    ):
        order = [row[0] for row in await cur.fetchall()]
    redundant: list[str] = []
    prev: tuple[str, Ids] | None = None
    # One checkpoint at a time: a long history's checkpoints are tens of MB each.
    for checkpoint_id in order[:-1]:
        async with (
            saver.lock,
            saver.conn.execute(
                "SELECT type, checkpoint FROM checkpoints WHERE thread_id = ? "
                "AND checkpoint_ns = '' AND checkpoint_id = ?",
                (thread_id, checkpoint_id),
            ) as cur,
        ):
            row = await cur.fetchone()
        if row is None:
            continue
        current = (checkpoint_id, await asyncio.to_thread(_decoded_ids, saver, row[0], row[1]))
        if prev is not None and _contained(prev[1], current[1]):
            redundant.append(prev[0])
        prev = current
    # The last one compared is the latest's parent, never deleted.
    if redundant:
        await _delete_checkpoints(saver, thread_id, redundant)
    return len(redundant)


async def prune_all(saver: Any, thread_ids: list[str]) -> int:
    """Trim every chat the database holds, oldest work first, one thread at a time."""
    removed = 0
    for thread_id in thread_ids:
        try:
            removed += await prune_superseded_checkpoints(saver, thread_id)
        except Exception:  # noqa: BLE001 -- one unreadable thread doesn't stop the rest
            logger.warning("Could not prune checkpoints of %s", thread_id, exc_info=True)
    return removed


def compact_if_wasteful(path: Path) -> bool:
    """Shrink a database that is mostly free pages, before anything opens it.

    `VACUUM INTO` writes a compact copy beside it; the copy is checked and then swapped in
    with one rename, so the original is never changed in place and an interrupted run
    leaves it whole. Skipped when the disk can't hold the copy plus the start reserve, or
    when another process still has the database open (its WAL is still there)."""
    if not path.exists():
        return False
    copy = path.with_name(path.name + ".compact")
    copy.unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        page_size, pages, free_pages = (
            conn.execute(f"PRAGMA {name}").fetchone()[0]
            for name in ("page_size", "page_count", "freelist_count")
        )
        waste = free_pages * page_size
        live = (pages - free_pages) * page_size
        if waste < COMPACT_WASTE or waste < live:
            return False
        if free_space(path) < live + START_RESERVE:
            logger.warning(
                "Not compacting %s: the disk can't hold a %s copy", path, format_size(live)
            )
            return False
        counts = _row_counts(conn)
        conn.execute("VACUUM INTO ?", (str(copy),))
    finally:
        conn.close()
    try:
        check = sqlite3.connect(copy)
        try:
            healthy = check.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            healthy = healthy and _row_counts(check) == counts
        finally:
            check.close()
        busy = any(Path(f"{path}{suffix}").exists() for suffix in ("-wal", "-shm"))
        if not healthy or busy:
            logger.warning(
                "Not compacting %s: %s", path, "copy failed its check" if not healthy else "in use"
            )
            return False
        os.replace(copy, path)
        logger.info("Compacted %s, %s freed", path, format_size(waste))
        return True
    finally:
        copy.unlink(missing_ok=True)


def _row_counts(conn: sqlite3.Connection) -> tuple[int, ...]:
    return tuple(
        conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
        for table in ("checkpoints", "writes")
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone()
    )


@asynccontextmanager
async def open_checkpointer(path: Path) -> AsyncIterator[BoundedSqliteSaver]:
    try:
        await asyncio.to_thread(compact_if_wasteful, path)
    except (sqlite3.Error, OSError):
        logger.warning("Could not compact %s", path, exc_info=True)
    async with BoundedSqliteSaver.from_conn_string(str(path)) as opened:
        saver = cast(BoundedSqliteSaver, opened)
        saver.path = path
        await saver.setup()
        await saver.conn.execute(f"PRAGMA journal_size_limit = {WAL_LIMIT}")
        yield saver
