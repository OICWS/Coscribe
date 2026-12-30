"""The conversation checkpoint database: kept bounded and kept off a full disk (Bug 51).

The SQLite checkpoint holds ranges of JSONL lines. Within one compaction epoch,
a checkpoint whose messages all occur in its successor adds nothing to paging back.
Kept always: the latest checkpoint, its parent, and their pending writes (an open
approval or an interrupted run resumes from them), and the last checkpoint before each
removal (/compact, /clear, edit, rewind), where `ConversationHistory` finds an earlier
epoch. Scheduled and workflow runs retry from older checkpoints, so only threads a chat
session marks bounded are pruned.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import weakref
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

logger = logging.getLogger(__name__)

MiB = 1024 * 1024
# A turn needs room for its own checkpoints; below this none starts.
START_RESERVE = 1024 * MiB
# Below this a running chat is stopped; other runs fail their next checkpoint.
STOP_RESERVE = 512 * MiB
# Below this nothing more is written. A sampled check before each write, not a quota.
FLOOR = 128 * MiB
# SQLite keeps a WAL at its largest size until told otherwise.
WAL_LIMIT = 64 * MiB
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
    if "message_ranges" in checkpoint:
        return frozenset(str(n) for a, b in checkpoint["message_ranges"] for n in range(a, b))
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


class BoundedSqliteSaver(AsyncSqliteSaver, ABC):
    """Drops a bounded thread's superseded checkpoints as they are written, and stops
    writing before the disk fills."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.path: Path | None = None
        # Weak, so a session the server lets go of isn't kept alive by the shared saver.
        self._bounded: dict[str, Callable[[], Callable[[int], None] | None]] = {}
        # Per bounded thread, the two newest checkpoints written by this process.
        self._recent: dict[str, list[tuple[str, Ids]]] = {}

    def bound(self, thread_id: str, on_low_space: Callable[[int], None]) -> None:
        if thread_id.startswith("scheduled-") or "~" in thread_id:
            return
        if hasattr(on_low_space, "__func__"):
            self._bounded[thread_id] = weakref.WeakMethod(on_low_space)
        else:
            self._bounded[thread_id] = lambda: on_low_space

    def _check_space(self, thread_id: str) -> None:
        if self.path is None:
            return
        free = free_space(self.path)
        if free >= STOP_RESERVE:
            return
        ref = self._bounded.get(thread_id)
        stop = ref() if ref is not None else None
        if stop is None or free < FLOOR:
            raise LowDiskSpace(free)
        stop(free)

    @abstractmethod
    async def _save(self, config: Any, checkpoint: Any, metadata: Any, drop: str | None) -> Any:
        """Publish the new checkpoint and retire a superseded one in the same transaction."""

    def put(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        # A synchronous graph must use the same append transaction. Blocking its own
        # saver loop would prevent that transaction from ever starting.
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is self.loop:
            raise asyncio.InvalidStateError("Use await saver.aput() on the saver event loop")
        write = self.aput(config, checkpoint, metadata, new_versions)
        return asyncio.run_coroutine_threadsafe(write, self.loop).result()

    async def aput(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        thread = str(config["configurable"]["thread_id"])
        async with self.lock:
            self._check_space(thread)
            bounded = thread in self._bounded and not config["configurable"]["checkpoint_ns"]
            recent = self._recent.get(thread, []) if bounded else []
            drop = None
            if len(recent) == 2 and _contained(recent[0][1], recent[1][1]):
                drop = recent[0][0]
            saved = await self._save(config, checkpoint, metadata, drop)
            if bounded:
                self._recent[thread] = [*recent[-1:], (checkpoint["id"], _ids_of(checkpoint))]
            return saved

    async def aput_writes(
        self, config: Any, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = ""
    ) -> None:
        # A task's writes record work already done (a tool's result), so they go through
        # until the floor; the next checkpoint is where a run stops.
        if self.path is not None and (free := free_space(self.path)) < FLOOR:
            raise LowDiskSpace(free)
        await super().aput_writes(config, writes, task_id, task_path)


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
    if thread_id.startswith("scheduled-") or "~" in thread_id:
        return 0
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
