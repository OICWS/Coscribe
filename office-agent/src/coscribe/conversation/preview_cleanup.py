"""Removes the page previews under `<state_dir>/previews/` that nothing stored shows any more.

A preview can't be made again once its file has changed, so one is removed only on evidence:
nothing named it at one moment, and every record of that moment was read. Records move while
they are read (a conversation is copied and its source deleted), so a run that missed one of
them removes nothing. Afterwards nothing can name such a picture again: every picture gets a
new random name, and a name spreads only by copying a record that has it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import AsyncIterator, Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..runtime import ToolMetadata
from ..state_files import read_bytes_with_retry, read_state, write_state
from ..tools import get_subagent_transcript

logger = logging.getLogger(__name__)

HOUR = 60 * 60
# The start of the app has work of its own.
START_DELAY = 10 * 60
RUN_EVERY = 24 * HOUR
# A turn still running may hold a picture's name that no record has yet.
YOUNG = 24 * HOUR
# Between two checkpoints, so a turn waits for one read at most.
_PAUSE = 0.01
# How often to look for a moment at which no record file changes.
_TRIES = 10
_BETWEEN_TRIES = 0.5

_PICTURE = re.compile(r"[0-9a-f]{32}\.png")
_NAMED = re.compile(rb"[0-9a-f]{32}\.png")

_LAST_RUN = "preview-cleanup.json"
# Every conversation's store until the conversion of #1922. It stays on disk afterwards, and a
# conversation it could not convert is only there.
_FIRST_STORE = "runtime_lg_checkpoints.sqlite"

# Programs, their data and scratch files. None is a record of what the app shows.
_NO_RECORDS = frozenset(
    {
        "codex",
        "command-sandbox",
        "foreign-decks",
        "libreoffice",
        "node-env",
        "previews",
        "python",
        "screenshots",
        "script-edits",
        "script-env",
        "script-inputs",
        "script-scratch",
    }
)
# Logs: a deleted conversation's pictures would stay as long as a line about it.
_LOGS = frozenset({"audit.jsonl", "turns.jsonl", "turns.1.jsonl"})
# Databases are read through what owns them. The rest never names a preview.
_NOT_READ = re.compile(
    r"\.(sqlite3?|db)(-wal|-shm|-journal)?$|\.(log|png|jpe?g|gif|webp|pdf)$", re.IGNORECASE
)


# (conversation, checkpoint) of everything the conversations' store holds.
_Stored = frozenset[tuple[str, str]]


class _CannotTell(Exception):
    """Something that could name a picture was not read."""


class _Changed(_CannotTell):
    """A record moved or went before it was read. Another run may do better."""


@dataclass(frozen=True)
class Removed:
    files: int = 0
    size: int = 0
    # Why nothing could be decided, None when everything was read.
    kept_all_because: str | None = None
    # That was only because something changed meanwhile.
    changed: bool = False


class _Copies:
    """The conversations being copied: until the copy is stored, only memory may name its
    pictures."""

    def __init__(self) -> None:
        self.started = 0
        self.under_way = 0

    @contextmanager
    def one(self) -> Iterator[None]:
        self.started += 1
        self.under_way += 1
        try:
            yield
        finally:
            self.under_way -= 1


copies = _Copies()


class PreviewCleanup:
    def __init__(
        self,
        state_dir: Path,
        checkpointer: Callable[[], Any],
        sessions: Mapping[str, Any],
    ) -> None:
        self._state_dir = state_dir
        self._checkpointer = checkpointer
        self._sessions = sessions
        self._lock = asyncio.Lock()

    async def repeat(self) -> None:
        """Once a day for as long as the app runs, however often it is restarted."""
        await asyncio.sleep(START_DELAY)
        while True:
            try:
                if await asyncio.to_thread(self._due):
                    done = await self.run()
                    if done.kept_all_because:
                        logger.warning("No preview was removed: %s", done.kept_all_because)
                    elif done.files:
                        logger.info("Removed %d unused previews, %d bytes", done.files, done.size)
                    if not done.changed:
                        await asyncio.to_thread(
                            write_state, self._state_dir / _LAST_RUN, {"at": time.time()}
                        )
            except Exception:
                logger.exception("The preview clean-up failed")
            await asyncio.sleep(HOUR)

    def _due(self) -> bool:
        last = read_state(self._state_dir / _LAST_RUN, dict, changing=True).get("at")
        # A time in the future is from before the computer's clock was set back.
        return not isinstance(last, int | float) or not 0 <= time.time() - last < RUN_EVERY

    async def run(self) -> Removed:
        async with self._lock:
            try:
                unused = await self._unused()
            except Exception as error:
                # Whatever the reason, not everything was read.
                logger.debug("A look for unused previews stopped", exc_info=True)
                return Removed(
                    kept_all_because=str(error) or type(error).__name__,
                    changed=isinstance(error, _Changed),
                )
            return await asyncio.to_thread(self._remove, unused)

    async def stored_conversations(self) -> AsyncIterator[tuple[str, bytes]]:
        """Each conversation's ID with everything one of its stored checkpoints holds, packed:
        text in it is plain UTF-8."""
        saver = self._checkpointer()
        await saver.setup()
        cursor = await saver.conn.execute("SELECT DISTINCT thread_id FROM checkpoints")
        threads = [str(thread_id) for (thread_id,) in await cursor.fetchall()]
        async for (thread_id, _), data in _checkpoints(saver, threads):
            yield thread_id, data

    def turn_running(self) -> bool:
        """Whether a conversation is at work, or waits for the person part way."""
        return any(session._turn_lock.locked() for session in self._sessions.values())

    async def _unused(self) -> set[str]:
        names = await asyncio.to_thread(self._old_pictures)
        return names - await self._named() if names else names

    def _old_pictures(self) -> set[str]:
        newest = time.time() - YOUNG
        try:
            with os.scandir(self._state_dir / "previews") as entries:
                return {
                    e.name
                    for e in entries
                    if _PICTURE.fullmatch(e.name)
                    and e.is_file(follow_symlinks=False)
                    and e.stat(follow_symlinks=False).st_mtime < newest
                }
        except FileNotFoundError:
            return set()

    def _remove(self, names: Iterable[str]) -> Removed:
        files = size = 0
        for name in names:
            path = self._state_dir / "previews" / name
            try:
                freed = path.stat().st_size
                path.unlink()
            except OSError:
                # Open in another program: the next run takes it.
                continue
            files, size = files + 1, size + freed
        return Removed(files, size)

    async def _named(self) -> set[str]:
        saver = self._checkpointer()
        first = self._state_dir / _FIRST_STORE
        at = getattr(saver, "path", None)
        if first.exists() and (at is None or Path(at).resolve() != first.resolve()):
            raise _CannotTell("some conversations may still be only in the earlier store")
        await saver.setup()
        named, stored = await self._at_one_moment(saver)
        # What is stored from here on only repeats what that moment had, so only a
        # checkpoint of that moment that is gone can hide a name.
        read: set[tuple[str, str]] = set()
        async for key, data in _checkpoints(saver, {thread_id for thread_id, _ in stored}):
            read.add(key)
            named |= await asyncio.to_thread(_names, data)
        if not stored <= read:
            raise _Changed("a conversation changed while it was read")
        return named

    async def _at_one_moment(self, saver: Any) -> tuple[set[str], _Stored]:
        """What everything but the conversations names, and which checkpoints there are, both as
        of one moment: no record file changed from before it to after it."""
        for _ in range(_TRIES):
            copied = copies.started
            before = await asyncio.to_thread(self._versions)
            named = self._on_screen() | await asyncio.to_thread(self._in_files)
            cursor = await saver.conn.execute("SELECT thread_id, checkpoint_id FROM checkpoints")
            stored = frozenset((str(t), str(c)) for t, c in await cursor.fetchall())
            named |= self._on_screen()
            still = copies.started == copied and not copies.under_way
            if still and await asyncio.to_thread(self._versions) == before:
                return named, stored
            await asyncio.sleep(_BETWEEN_TRIES)
        raise _Changed("records kept changing")

    def _versions(self) -> dict[Path, tuple[int, int, int]]:
        versions = {}
        effects = [self._state_dir / f"effects.sqlite{end}" for end in ("", "-wal", "-journal")]
        for path in [*self._records(), *effects]:
            try:
                now = path.stat()
            except FileNotFoundError:
                continue
            # Reading a database leaves an empty log beside it.
            if now.st_size or path not in effects:
                versions[path] = (now.st_mtime_ns, now.st_size, now.st_ino)
        return versions

    def _in_files(self) -> set[str]:
        named: set[str] = set()
        for reply in ToolMetadata.recorded_replies(self._state_dir):
            named |= _names(reply.encode())
        for path in self._records():
            named |= _named_in_file(path)
        return named

    def _records(self) -> Iterator[Path]:
        def failed(error: OSError) -> None:
            if not isinstance(error, FileNotFoundError):
                raise error

        root = self._state_dir.resolve()
        for folder, subfolders, files in os.walk(root, onerror=failed):
            here = Path(folder)
            if here == root:
                subfolders[:] = [s for s in subfolders if s.lower() not in _NO_RECORDS]
            for name in subfolders:
                # The walk doesn't go into a link, and what it holds would be missed.
                if (here / name).resolve() != here / name:
                    raise _CannotTell(f"{name} is a link to another folder")
            for name in files:
                if name not in _LOGS and not _NOT_READ.search(name):
                    yield here / name

    def _on_screen(self) -> set[str]:
        """The pictures only this process knows: an open approval card's, which is drawn again
        after a restart, and those of a sub-agent's own steps, shown until the app closes."""
        shown: list[Any] = [
            event for s in self._sessions.values() for event in s._approvals.open_prompts.values()
        ]
        for record in (self._state_dir / "subagent_tasks").glob("*.json"):
            shown.append(get_subagent_transcript(record.stem))
        return _names(json.dumps(shown, default=repr).encode())


async def _checkpoints(
    saver: Any, threads: Iterable[str]
) -> AsyncIterator[tuple[tuple[str, str], bytes]]:
    """Every checkpoint kept of these conversations: paging back shows what a compaction or an
    edit took out of the newest."""
    for thread_id in threads:
        config = {"configurable": {"thread_id": thread_id}}
        before = None
        # One at a time, because `alist` holds the saver's lock until it ends.
        while page := [c async for c in saver.alist(config, before=before, limit=1)]:
            before = page[0].config
            key = (thread_id, before["configurable"]["checkpoint_id"])
            yield key, await asyncio.to_thread(_packed, saver.serde, page[0])
            await asyncio.sleep(_PAUSE)


def _names(data: bytes) -> set[str]:
    return {name.decode() for name in _NAMED.findall(data)}


def _packed(serde: Any, stored: Any) -> bytes:
    # Packed again, any kind of message or pending write is searched whole, whatever its fields.
    _, data = serde.dumps_typed([stored.checkpoint, stored.metadata, stored.pending_writes])
    return bytes(data)


def _named_in_file(path: Path) -> set[str]:
    try:
        data = read_bytes_with_retry(path)
    except FileNotFoundError:
        return set()
    if path.suffix == ".json":
        try:
            json.loads(data)
        except (ValueError, RecursionError) as error:
            raise _CannotTell(f"{path.name} is damaged") from error
    return _names(data)
