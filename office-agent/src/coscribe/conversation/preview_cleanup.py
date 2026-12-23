"""Removes the page previews under `<state_dir>/previews/` that nothing stored shows any more.

A preview can't be made again once its file has changed, so one is removed only on evidence:
everything that could name it was read, and nothing changed from before the reading until after
the picture was moved out of the folder. Looking first and deleting then would leave a gap in
which a message naming the picture can be saved. Moved away first, a name saved before the last
check is seen, and the picture goes back; one saved later names a picture that is already gone.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import time
from collections.abc import AsyncIterator, Callable, Iterable, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager, suppress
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
# Another app on this state folder can have a message naming a picture on its way when the picture
# is moved. A turn saves the person's message before anything else, so by then it is stored.
_SETTLE = 10
# Inside the previews folder: pictures on their way out, until the last check.
_GOING = "removing"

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


class _CannotTell(Exception):
    """Something that could name a picture was not read."""


class _Changed(_CannotTell):
    """Something was written while everything was read. Another run may do better."""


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
        self.under_way = 0

    @contextmanager
    def one(self) -> Iterator[None]:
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
        await asyncio.to_thread(self._put_back)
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
                return await self._removed()
            except Exception as error:
                # Whatever the reason, not everything was read.
                logger.debug("A look for unused previews stopped", exc_info=True)
                return Removed(
                    kept_all_because=str(error) or type(error).__name__,
                    changed=isinstance(error, _Changed),
                )
            finally:
                # Also when the app closes part way.
                self._put_back()

    async def stored_conversations(self) -> AsyncIterator[tuple[str, bytes]]:
        """Each conversation's ID with everything one of its stored checkpoints holds, packed:
        text in it is plain UTF-8."""
        saver = self._checkpointer()
        await saver.setup()
        cursor = await saver.conn.execute("SELECT DISTINCT thread_id FROM checkpoints")
        for (thread_id,) in await cursor.fetchall():
            async for data in _checkpoints(saver, str(thread_id)):
                yield str(thread_id), data

    def turn_running(self) -> bool:
        """Whether a conversation is at work, or waits for the person part way."""
        return any(session._turn_lock.locked() for session in self._sessions.values())

    async def _removed(self) -> Removed:
        await asyncio.to_thread(self._put_back)
        names = await asyncio.to_thread(self._old_pictures)
        if not names:
            return Removed()
        saver = self._checkpointer()
        await saver.setup()
        before = await self._versions(saver)
        names -= await self._named(saver)
        if not names:
            return Removed()
        await asyncio.to_thread(self._move_away, names)
        await asyncio.sleep(_SETTLE)
        async with self._no_saves(saver):
            if await self._versions(saver) != before or self._saving_soon():
                raise _Changed("something was saved meanwhile")
            if names & self._on_screen():
                raise _Changed("a card opened meanwhile")
            return await asyncio.to_thread(self._remove, names)

    @asynccontextmanager
    async def _no_saves(self, saver: Any) -> AsyncIterator[None]:
        """No conversation is saved meanwhile, by this process or, as with the CLI beside the
        app, through another connection: a save waits."""
        async with saver.lock:
            try:
                await saver.conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as error:
                raise _Changed("another program is saving") from error
            try:
                yield
            finally:
                await saver.conn.rollback()

    def _saving_soon(self) -> bool:
        """Whether a turn at work or a copy may hold a name that only memory has yet."""
        at_work = (
            s._turn_lock.locked() and not s._approvals.open_prompts for s in self._sessions.values()
        )
        return copies.under_way > 0 or any(at_work)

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

    def _move_away(self, names: Iterable[str]) -> None:
        folder = self._state_dir / "previews"
        (folder / _GOING).mkdir(exist_ok=True)
        for name in names:
            # Open in another program: the next run takes it.
            with suppress(OSError):
                (folder / name).rename(folder / _GOING / name)

    def _put_back(self) -> None:
        folder = self._state_dir / "previews"
        for path in list((folder / _GOING).glob("*")):
            with suppress(OSError):
                path.rename(folder / path.name)
        with suppress(OSError):
            (folder / _GOING).rmdir()

    def _remove(self, names: Iterable[str]) -> Removed:
        """Only what this run looked for: another app on the same folder may be moving others."""
        files = size = 0
        for name in names:
            path = self._state_dir / "previews" / _GOING / name
            try:
                freed = path.stat().st_size
                path.unlink()
            except OSError:
                continue
            files, size = files + 1, size + freed
        return Removed(files, size)

    async def _named(self, saver: Any) -> set[str]:
        first = self._state_dir / _FIRST_STORE
        at = getattr(saver, "path", None)
        if first.exists() and (at is None or Path(at).resolve() != first.resolve()):
            raise _CannotTell("some conversations may still be only in the earlier store")
        named = self._on_screen() | await asyncio.to_thread(self._in_files)
        async for _, data in self.stored_conversations():
            named |= await asyncio.to_thread(_names, data)
        return named

    async def _versions(self, saver: Any) -> tuple[dict[Path, tuple[int, int, int]], int, int]:
        """Something that differs after any write to a record: the state of every record file,
        and what other connections and this one wrote to the conversations' store."""
        files = await asyncio.to_thread(self._file_versions)
        cursor = await saver.conn.execute("PRAGMA data_version")
        (others,) = await cursor.fetchone()
        # Read last: from here to the caller's next look at the turns nothing else can run.
        return files, others, saver.conn.total_changes

    def _file_versions(self) -> dict[Path, tuple[int, int, int]]:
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


async def _checkpoints(saver: Any, thread_id: str) -> AsyncIterator[bytes]:
    """Every checkpoint kept of a conversation, packed: paging back shows what a compaction or
    an edit took out of the newest."""
    config = {"configurable": {"thread_id": thread_id}}
    before = None
    # One at a time, because `alist` holds the saver's lock until it ends.
    while page := [c async for c in saver.alist(config, before=before, limit=1)]:
        before = page[0].config
        yield await asyncio.to_thread(_packed, saver.serde, page[0])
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
