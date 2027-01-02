"""One append-only message file per thread. Only SQLite publishes its lines."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Coroutine, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing, contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple, cast
from uuid import uuid4

from langchain_core.messages import BaseMessage, message_to_dict, messages_from_dict
from langgraph.checkpoint.base import get_checkpoint_metadata
from langgraph.checkpoint.serde.base import SerializerProtocol

from .. import chat_cleanup, file_history
from ..state_files import UnreadableChat
from .checkpoint_store import WAL_LIMIT, BoundedSqliteSaver
from .messages import starts_a_turn

__all__ = ["ChatSaver", "FullHistoryRequired", "MessagePage", "message_pages", "open_chat_store"]

logger = logging.getLogger(__name__)
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(thread TEXT PRIMARY KEY,name TEXT,end INT,ranges TEXT);
CREATE TABLE IF NOT EXISTS lines(thread TEXT,n INT,pos INT,size INT,digest BLOB,
    PRIMARY KEY(thread,n)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS garbage(name TEXT PRIMARY KEY);
"""
Ranges = list[list[int]]
_TOOL_LINE = b'"message": {"type": "tool"'
# Where a line can name a file inside a JSON text of its own, spelled in any of JSON's escapes.
# In a result, a file its call did not name. The shared start lets one search pass over the long
# results quickly.
_MADE_A_FILE = re.compile(rb'\\"(?:files_written|converted_from|saved_as_copy\\": true|file\\":)')
# In the other lines, a `UseTool` call's arguments sent as text or a quoted list of attached
# files. A message in parts is shown joined, so words can also run from one part into the next.
_NOT_AS_SHOWN = (b'"arguments": "', b'"content": [', b"in the workspace: [")


def _ranges(numbers: list[int]) -> Ranges:
    spans: Ranges = []
    for n in numbers:
        if spans and spans[-1][1] == n:
            spans[-1][1] += 1
        else:
            spans.append([n, n + 1])
    return spans


def _file(folder: Path, name: str) -> Path:
    path = folder / name
    if (
        folder.resolve() != folder.parent.resolve() / folder.name
        or not re.fullmatch(r"[\w-]+-[a-f0-9]{32}\.jsonl", name)
        or path.is_symlink()
    ):
        raise ValueError("Invalid chat file name")
    return path


def _open(path: Path, mode: str, *, buffering: int = -1) -> BinaryIO:
    for delay in (0.02, 0.04, 0.06, 0.08):
        try:
            return cast(BinaryIO, path.open(mode, buffering=buffering))
        except PermissionError:
            time.sleep(delay)
    return cast(BinaryIO, path.open(mode, buffering=buffering))


def _header(thread: str) -> bytes:
    return json.dumps({"version": 1, "thread": thread}).encode() + b"\n"


def _tuples(value: Any, path: list[Any]) -> Iterator[list[Any]]:
    # Msgpack treats tuples in compaction provenance as lists. Restore children first.
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _tuples(item, [*path, key])
    elif isinstance(value, (tuple, list)):
        for i, item in enumerate(value):
            yield from _tuples(item, [*path, i])
        if isinstance(value, tuple):
            yield path


def _decode(serde: Any, record: Any) -> Any:
    if "message" in record:
        return messages_from_dict([record["message"]])[0]
    msg = serde.loads_typed((record["type"], base64.b64decode(record["packed"])))
    for path in record.get("tuples", []):
        parent = vars(msg)
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = tuple(parent[path[-1]])
    return msg


def same(a: Any, b: Any) -> bool:
    """Compare round trips structurally when a nested NaN defeats ordinary equality."""
    if type(a) is not type(b):
        return False
    # LangChain equality ignores generated IDs, but a cached line must name the exact message.
    if isinstance(a, BaseMessage) and a.id != b.id:
        return False
    if a == b:
        return True
    if isinstance(a, float):
        return math.isnan(a) and math.isnan(b)
    if isinstance(a, BaseMessage):
        return same(message_to_dict(a), message_to_dict(b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(v, b[k]) for k, v in a.items())
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    return False


def _encode(serde: Any, msg: Any) -> bytes:
    try:
        body = json.dumps({"message": message_to_dict(msg)}, ensure_ascii=False, allow_nan=False)
        encoded = body.encode("utf-8", "backslashreplace")
        if same(_decode(serde, json.loads(encoded)), msg):
            return encoded
    except (AttributeError, TypeError, ValueError):
        pass
    kind, raw = serde.dumps_typed(msg)
    record: dict[str, Any] = {"type": kind, "packed": base64.b64encode(raw).decode()}
    if not same(serde.loads_typed((kind, raw)), msg):
        record["tuples"] = list(_tuples(vars(msg), []))
    encoded = json.dumps(record).encode()
    if not same(_decode(serde, json.loads(encoded)), msg):
        raise ValueError("Cannot store a chat message losslessly")
    return encoded


def _read(stream: BinaryIO, serde: Any, index: tuple[Any, ...]) -> Any:
    n, pos, size, digest = index
    stream.seek(pos)
    line = stream.read(size)
    prefix = f'{{"n":{n},'.encode()
    body = b"{" + line[len(prefix) : -1]
    if (
        not line.startswith(prefix)
        or not line.endswith(b"\n")
        or hashlib.sha256(body).digest() != digest
    ):
        raise ValueError(f"Damaged chat line {n}")
    return _decode(serde, json.loads(body))


@contextmanager
def _reading_chat() -> Iterator[None]:
    try:
        yield
    except FileNotFoundError as exc:
        raise UnreadableChat("This chat’s message file is missing.") from exc
    except (OSError, ValueError, TypeError, LookupError, OverflowError) as exc:
        raise UnreadableChat("This chat’s message file is damaged or unreadable.") from exc


class FullHistoryRequired(RuntimeError):
    """Discard this display iterator and use the full graph reader."""


class _Head(NamedTuple):
    checkpoint_id: str
    kind: str
    blob: bytes
    pending: int
    row_id: int
    parent: str | None
    metadata: bytes | None


class _Position(NamedTuple):
    # Private to one iterator. Never a graph config or a caller-supplied offset.
    checkpoint_id: str
    stamp: tuple[int, str | None, str, bytes, bytes | None]
    name: str
    spans: Ranges
    total: int
    updated_at: str | None


class _Window(NamedTuple):
    messages: list[Any]
    checkpoint_id: str
    start: int
    stop: int
    total: int
    updated_at: str | None


class MessagePage(NamedTuple):
    """Complete turns in display order. Pending writes still belong to the graph."""

    messages: list[Any]
    checkpoint_id: str
    has_more: bool
    pending_writes: bool


def _page_index(cp: Any) -> tuple[str, Ranges]:
    if "messages" in cp["channel_values"]:
        raise ValueError("Unindexed messages")
    if "message_ranges" not in cp and "message_file" not in cp:
        return "", []
    name, spans = cp["message_file"], cp["message_ranges"]
    if name is None and spans == []:
        return "", []
    if not isinstance(name, str) or not name or not isinstance(spans, list) or not spans:
        raise ValueError("Invalid chat index")
    for a, b in spans:
        if type(a) is not int or type(b) is not int or not 1 <= a < b:
            raise ValueError("Invalid chat range")
    return name, spans


def _take_page(
    db: sqlite3.Connection,
    stream: BinaryIO,
    serde: Any,
    thread: str,
    end: int,
    spans: Ranges,
    limit: int,
) -> list[Any]:
    # A replacement can have a higher line number than the messages that follow it.
    # Only the checkpoint's ordered ranges describe the conversation.
    page: list[Any] = []
    while spans:
        a, b = spans.pop()
        rows = db.execute(
            "SELECT n,pos,size,digest FROM lines WHERE thread=? AND n>=? AND n<? ORDER BY n DESC",
            (thread, a, b),
        )
        with closing(rows):
            for row in rows:
                b -= 1
                n, pos, size, _ = row
                if n != b or pos < 0 or not 0 < size <= end - pos:
                    raise ValueError("Invalid chat line index")
                message = _read(stream, serde, row)
                page.append(message)
                # Grant checks need the entire turn, including its opening request.
                if len(page) >= limit and starts_a_turn(message):
                    if a < b:
                        spans.append([a, b])
                    page.reverse()
                    return page
        if b != a:
            raise ValueError("Missing chat line")
    page.reverse()
    return page


def restore(db: sqlite3.Connection, folder: Path, serde: Any, thread: str, cp: Any) -> Any:
    spans = cp.pop("message_ranges", None)
    if spans is None:
        return cp
    expected = cp.pop("message_file")
    messages: list[Any] = []
    cp["channel_values"]["messages"] = messages
    if spans:
        row = db.execute("SELECT name FROM files WHERE thread=?", (thread,)).fetchone()
        if not row or expected != row[0]:
            raise ValueError("Missing chat file index")
        with _open(_file(folder, row[0]), "rb") as stream:
            if stream.readline() != _header(thread):
                raise ValueError("Wrong chat file")
            for a, b in spans:
                rows = db.execute(
                    "SELECT n,pos,size,digest FROM lines "
                    "WHERE thread=? AND n>=? AND n<? ORDER BY n",
                    (thread, a, b),
                )
                start = len(messages)
                messages.extend(_read(stream, serde, r) for r in rows)
                if len(messages) - start != b - a:
                    raise ValueError("Missing chat line")
    return cp


class MessageLog:
    def __init__(self, folder: Path, serde: SerializerProtocol):
        self.folder, self.serde = folder, serde
        self.cache: dict[str, tuple[list[tuple[Any, int]], dict[bytes, int]]] = {}

    def _append(
        self,
        db: sqlite3.Connection,
        thread: str,
        name: str,
        messages: list[Any],
        stream: BinaryIO,
        previous: list[int],
        tail: bool,
    ) -> Ranges:
        # Cache independent values, never live graph objects. An ID alone survives edits.
        cache, index = self.cache.pop(name, ([], {}))
        current: list[tuple[Any, int]] = []
        pending: dict[bytes, tuple[int, int, int]] = {}
        # Pick up lines committed by other processes since the last successful append.
        index.update(
            db.execute("SELECT digest,n FROM lines WHERE thread=? AND n>?", (thread, len(index)))
        )
        for i, msg in enumerate(messages):
            if i < len(cache) and same(msg, cache[i][0]):
                current.append(cache[i])
                continue
            body = _encode(self.serde, msg)
            digest = hashlib.sha256(body).digest()
            if digest not in index:
                number = len(index) + 1
                line = f'{{"n":{number},'.encode() + body[1:] + b"\n"
                pending[digest] = (number, stream.tell(), len(line))
                stream.write(line)
                index[digest] = number
            current.append((deepcopy(msg), index[digest]))
        refs = [n for _, n in current]
        spans = _ranges(refs)
        if tail or refs != previous + [x[0] for x in pending.values()]:
            stream.write(json.dumps({"ranges": spans}).encode() + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
        db.executemany(
            "INSERT INTO lines VALUES(?,?,?,?,?)",
            [(thread, *value, key) for key, value in pending.items()],
        )
        # Bound both the payload and object count per entry. File names never survive ID reuse.
        if stream.tell() <= 8 * 1024**2 and len(current) + len(index) <= 16384:
            self.cache[name] = current, index
            if len(self.cache) > 4:
                del self.cache[next(iter(self.cache))]
        return spans

    def store(self, db: sqlite3.Connection, thread: str, cp: Any) -> tuple[str, bytes]:
        values = cp["channel_values"].copy()
        if not isinstance(values.get("messages"), list):
            return self.serde.dumps_typed(cp)
        msgs = values.pop("messages")
        row = db.execute("SELECT name,end,ranges FROM files WHERE thread=?", (thread,)).fetchone()
        spans: Ranges = []
        if msgs or row:
            slug = re.sub(r"[^a-zA-Z0-9_-]", "_", thread[:48]) or "chat"
            name, end, prev = row or (f"{slug}-{uuid4().hex}.jsonl", 0, "[]")
            with _open(_file(self.folder, name), "r+b" if row else "x+b") as f:
                if not row:
                    f.write(_header(thread))
                elif f.readline() != _header(thread) or f.seek(0, 2) < end:
                    raise ValueError("Missing or damaged chat history")
                tail = bool(row and f.tell() > end)
                if tail:
                    f.seek(-1, 2)
                    if f.read() != b"\n":
                        f.write(b"\n")
                previous = [n for a, b in json.loads(prev) for n in range(a, b)]
                spans = self._append(db, thread, name, msgs, f, previous, tail)
                db.execute(
                    "INSERT OR REPLACE INTO files VALUES(?,?,?,?)",
                    (thread, name, f.tell(), json.dumps(spans)),
                )
        packed = dict(cp, channel_values=values, message_ranges=spans)
        packed["message_file"] = name if spans else None
        return self.serde.dumps_typed(packed)


def discard(db: sqlite3.Connection, thread: str) -> None:
    db.execute("INSERT INTO garbage SELECT name FROM files WHERE thread=?", (thread,))
    db.execute("DELETE FROM lines WHERE thread=?", (thread,))
    db.execute("DELETE FROM files WHERE thread=?", (thread,))
    db.execute("DELETE FROM writes WHERE thread_id=?", (thread,))
    db.execute("DELETE FROM checkpoints WHERE thread_id=?", (thread,))


def cleanup(db: sqlite3.Connection, folder: Path) -> None:
    for (name,) in db.execute("SELECT name FROM garbage").fetchall():
        try:
            _file(folder, name).unlink(missing_ok=True)
        except OSError:
            logger.warning("Will retry deleting %s at startup", name)
        else:
            db.execute("DELETE FROM garbage WHERE name=?", (name,))


class _BusyBeforeWrite(NamedTuple):
    # Once BEGIN succeeds, a retry could repeat an append or a committed write.
    error: sqlite3.OperationalError
    waited: float


class ChatSaver(BoundedSqliteSaver):
    database: Path
    log: MessageLog
    reader: sqlite3.Connection
    reads: ThreadPoolExecutor
    _prunes: set[asyncio.Task[None]] | None = None

    def start_prune(
        self, prune: Callable[[], Coroutine[Any, Any, None]]
    ) -> asyncio.Task[None] | None:
        # A turn can release its lock after shutdown has stopped accepting work.
        if self._prunes is None:
            return None
        task = asyncio.create_task(prune())
        self._prunes.add(task)
        task.add_done_callback(self._prunes.discard)
        return task

    @staticmethod
    @asynccontextmanager
    async def stop_startup_trim(trim: asyncio.Task[int] | None) -> AsyncIterator[None]:
        """Cancel the store-wide trim now and join it after the host stops scheduling work."""
        if trim is None:
            yield
            return
        trim.cancel()
        try:
            yield
        finally:
            (result,) = await asyncio.gather(trim, return_exceptions=True)
            if isinstance(result, Exception):
                logger.warning("Startup trim failed", exc_info=result)

    def _write(self, config: Any, cp: Any, metadata: Any, drop: str | None) -> Any:
        c = config["configurable"]
        thread, ns = str(c["thread_id"]), c["checkpoint_ns"]
        with closing(sqlite3.connect(self.database)) as db, db:
            started = time.monotonic()
            try:
                db.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if getattr(exc, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
                    raise
                return _BusyBeforeWrite(exc, time.monotonic() - started)
            packed = self.log.store(db, thread, cp)
            meta = json.dumps(get_checkpoint_metadata(config, metadata)).encode()
            db.execute(
                "INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?,?,?,?)",
                (thread, ns, cp["id"], c.get("checkpoint_id"), *packed, meta),
            )
            if drop is not None:
                where = " WHERE thread_id=? AND checkpoint_ns='' AND checkpoint_id=?"
                db.execute("DELETE FROM writes" + where, (thread, drop))
                db.execute("DELETE FROM checkpoints" + where, (thread, drop))
            owner = file_history.current_request.get()
            stamp = None
            if (
                owner
                and owner.fresh
                and not owner.generation
                and not ns
                and owner.chat == thread
                and self.database == chat_cleanup.database(owner.state)
                and any(
                    getattr(m, "id", None) == owner.key
                    for m in cp["channel_values"].get("messages") or []
                )
            ):
                stamp = chat_cleanup.stamp(db, thread)
        if owner and stamp and stamp[1] == cp["id"]:
            owner.checkpoint(stamp[0])
        return {"configurable": dict(thread_id=thread, checkpoint_ns=ns, checkpoint_id=cp["id"])}

    async def _save(self, config: Any, checkpoint: Any, metadata: Any, drop: str | None) -> Any:
        retried = False
        while True:
            task = asyncio.create_task(
                asyncio.to_thread(self._write, config, checkpoint, metadata, drop)
            )
            try:
                saved = await asyncio.shield(task)
            except BaseException:
                # Cancellation must not let a second writer use an uncommitted index.
                try:
                    await task
                finally:
                    self.log.cache.clear()
                raise
            if not isinstance(saved, _BusyBeforeWrite):
                return saved
            self.log.cache.clear()
            if retried:
                raise saved.error
            retried = True
            logger.warning(
                "Chat checkpoint write lock busy after %.2fs; retrying once", saved.waited
            )
            # A separate process may hold the write lock during a slow file sync.
            # Only acquisition failed, so there is no side effect to replay.
            await asyncio.sleep(0.05)
            self._check_space(str(config["configurable"]["thread_id"]))

    def _load(self, result: Any) -> Any:
        if result:
            thread = result.config["configurable"]["thread_id"]
            with _reading_chat():
                restore(self.reader, self.log.folder, self.serde, thread, result.checkpoint)
        return result

    def _read_page(self, thread: str, name: str, spans: Ranges, limit: int) -> list[Any]:
        with _reading_chat(), self.reader as db:
            db.execute("BEGIN")
            return self._read_turns(thread, name, spans, limit)

    def _read_turns(self, thread: str, name: str, spans: Ranges, limit: int) -> list[Any]:
        db = self.reader
        row = db.execute("SELECT name,end FROM files WHERE thread=?", (thread,)).fetchone()
        if not row or row[0] != name:
            raise ValueError("Missing chat file index")
        # A buffered header read would also fetch the first messages on every page.
        with _open(_file(self.log.folder, name), "rb", buffering=0) as stream:
            header = _header(thread)
            if stream.read(len(header)) != header:
                raise ValueError("Wrong chat file")
            return _take_page(db, stream, self.serde, thread, row[1], spans, limit)

    def _page_row(self, thread: str, namespace: str, cursor: str | None) -> _Head | None:
        # Check for pending writes without retrieving their (potentially large) values.
        query = (
            "SELECT checkpoint_id,type,checkpoint,EXISTS (SELECT 1 FROM writes w "
            "WHERE w.thread_id=c.thread_id AND w.checkpoint_ns=c.checkpoint_ns "
            "AND w.checkpoint_id=c.checkpoint_id),c.rowid,parent_checkpoint_id,"
            "CAST(metadata AS BLOB) FROM checkpoints c WHERE thread_id=? AND checkpoint_ns=?"
        )
        args = [thread, namespace]
        if cursor is not None:
            query += " AND checkpoint_id=?"
            args.append(cursor)
        row = self.reader.execute(query + " ORDER BY checkpoint_id DESC LIMIT 1", args).fetchone()
        return _Head(*row) if row else None

    def _unpack(self, row: _Head) -> Any:
        cp = self.serde.loads_typed((row.kind, row.blob))
        if cp["id"] != row.checkpoint_id:
            raise ValueError("Wrong checkpoint")
        return cp

    def _page_checkpoint(self, config: Any) -> tuple[str, str, bool, str, Ranges] | None:
        c = config.get("configurable") if isinstance(config, dict) else None
        if not isinstance(c, dict) or not isinstance(c.get("thread_id"), str) or not c["thread_id"]:
            raise ValueError("Invalid chat thread")
        if not isinstance(c.get("checkpoint_ns", ""), str):
            raise ValueError("Invalid checkpoint namespace")
        cursor = c.get("checkpoint_id")
        if "checkpoint_id" in c and (not isinstance(cursor, str) or not cursor):
            raise ValueError("Invalid checkpoint id")
        thread = c["thread_id"]
        row = self._page_row(thread, c.get("checkpoint_ns", ""), cursor)
        if row is None:
            if cursor is not None:
                raise ValueError("Unknown checkpoint id")
            return None
        with _reading_chat():
            name, spans = _page_index(self._unpack(row))
        return thread, row.checkpoint_id, bool(row.pending), name, spans

    def _current_turns(
        self, thread: str, limit: int, position: _Position | None
    ) -> tuple[_Position, list[Any]]:
        # Unlike a pinned archive, a display continuation must still describe the
        # latest root checkpoint. Read its identity and line positions in one snapshot.
        with _reading_chat(), self.reader as db:
            db.execute("BEGIN")
            row = self._page_row(thread, "", None)
            if row is None or row.pending:
                raise FullHistoryRequired
            # INSERT OR REPLACE can reuse a checkpoint id. The packed checkpoint
            # binds the log generation and the ordered ranges, including replacements.
            stamp = (
                row.row_id,
                row.parent,
                row.kind,
                hashlib.sha256(row.blob).digest(),
                hashlib.sha256(row.metadata).digest() if row.metadata is not None else None,
            )
            if position is None:
                cp = self._unpack(row)
                if "message_ranges" not in cp and "message_file" not in cp:
                    raise FullHistoryRequired
                name, spans = _page_index(cp)
                total = sum(b - a for a, b in spans)
                position = _Position(row.checkpoint_id, stamp, name, spans, total, cp.get("ts"))
            elif position.checkpoint_id != row.checkpoint_id or position.stamp != stamp:
                raise FullHistoryRequired
            messages = (
                self._read_turns(thread, position.name, position.spans, limit)
                if position.spans
                else []
            )
            return position, messages

    async def current_pages(self, thread: str, limit: int) -> AsyncIterator[_Window]:
        """Read the current epoch for display. This says nothing about orphan recovery."""
        if not isinstance(thread, str) or not thread or type(limit) is not int or limit <= 0:
            raise ValueError("Expected a thread and a positive message limit")
        loop = asyncio.get_running_loop()
        position = None
        stop = None
        while True:
            position, messages = await loop.run_in_executor(
                self.reads, self._current_turns, thread, limit, position
            )
            if stop is None:
                stop = position.total
            start = stop - len(messages)
            yield _Window(
                messages, position.checkpoint_id, start, stop, position.total, position.updated_at
            )
            if not position.spans:
                return
            stop = start

    async def aget_tuple(self, config: Any) -> Any:
        row = await super().aget_tuple(config)
        return await asyncio.get_running_loop().run_in_executor(self.reads, self._load, row)

    async def alist(self, config: Any, **kwargs: Any) -> AsyncIterator[Any]:
        async for result in super().alist(config, **kwargs):
            yield await asyncio.get_running_loop().run_in_executor(self.reads, self._load, result)

    def mentioned_files(self, thread: str, names: set[str]) -> set[str]:
        """Look beyond the current history, including lines superseded by edits and clears."""
        wanted = {name: name.lower().encode() for name in names}
        found: set[str] = set()

        def check(data: bytes) -> bool:
            lowered = data.lower()
            found.update(name for name, raw in wanted.items() if raw in lowered)
            return found == names

        with closing(sqlite3.connect(self.database)) as db:
            db.execute("BEGIN")
            # Workflow inputs and step results can exist only in state or a pending write.
            for (value,) in db.execute(
                "SELECT value FROM writes WHERE thread_id != ?"
                " UNION ALL SELECT checkpoint FROM checkpoints WHERE thread_id != ?",
                (thread, thread),
            ):
                if value is not None and check(value):
                    return found
            for other, name in db.execute(
                "SELECT thread,name FROM files WHERE thread!=?", (thread,)
            ):
                with _open(_file(self.log.folder, name), "rb") as stream:
                    if stream.readline() != _header(other):
                        raise ValueError("Wrong chat file")
                    indexes = db.execute(
                        "SELECT n,pos,size,digest FROM lines WHERE thread=? ORDER BY n", (other,)
                    )
                    for number, row in enumerate(indexes, 1):
                        if row[0] != number:
                            raise ValueError("Missing chat line")
                        message = _read(stream, self.serde, row)
                        if check(self.serde.dumps_typed(message)[1]):
                            return found
        return found

    def saved_with(self, thread: str, wanted: re.Pattern[str]) -> Iterator[dict[str, Any]]:
        """Saved messages that could hold what `wanted` finds in a stored line, newest first, as
        plain dicts, those that an edit, a rewind or a compaction left behind included. Of the
        tool results, by far most of a chat's bytes, only those naming a file they made."""
        with _reading_chat(), closing(sqlite3.connect(self.database)) as db:
            row = db.execute("SELECT name FROM files WHERE thread=?", (thread,)).fetchone()
            if row is None:
                return
            with _open(_file(self.log.folder, row[0]), "rb") as stream:
                data = stream.read()
            index = db.execute(
                "SELECT n,pos,size,digest FROM lines WHERE thread=? ORDER BY n DESC", (thread,)
            )
            for n, pos, size, digest in index:
                start, stop = f'{{"n":{n},'.encode(), pos + size
                tool = data.startswith(start + _TOOL_LINE, pos)
                if tool:
                    within = _MADE_A_FILE.search(data, pos, stop) is not None
                    if not within:
                        continue
                else:
                    within = any(data.find(mark, pos, stop) >= 0 for mark in _NOT_AS_SHOWN)
                body = b"{" + data[pos + len(start) : stop - 1]
                if hashlib.sha256(body).digest() != digest:
                    raise ValueError(f"Damaged chat line {n}")
                if body.startswith(b'{"message"'):
                    text = body.decode()
                    if within or wanted.search(text):
                        yield json.loads(text)["message"]
                else:
                    yield message_to_dict(_decode(self.serde, json.loads(body)))

    def _delete(
        self, thread: str, receipt: chat_cleanup.Receipt | None = None, checkpoint: str = ""
    ) -> None:
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if receipt is not None:
                    receipt.record(db, thread, checkpoint)
                discard(db, thread)
            with db:
                cleanup(db, self.log.folder)

    async def adelete_thread(
        self, thread_id: str, receipt: chat_cleanup.Receipt | None = None, checkpoint: str = ""
    ) -> None:
        async with self.lock:
            await asyncio.to_thread(self._delete, thread_id, receipt, checkpoint)
            self._recent.pop(thread_id, None)
            self._bounded.pop(thread_id, None)


async def message_pages(
    saver: ChatSaver, config: Any, *, limit: int
) -> AsyncGenerator[MessagePage]:
    """Newest page first from one committed checkpoint. The message limit extends
    to the start of the oldest turn on the page. Each iterator owns its position
    so callers cannot supply an arbitrary offset into a turn. If pending_writes
    is true, consult the graph to recover in-progress work before resuming.
    No file, SQLite transaction or saver lock is held between requests.
    """
    if type(limit) is not int or limit <= 0:
        raise ValueError("Expected a positive message limit")
    loop = asyncio.get_running_loop()
    row = await loop.run_in_executor(saver.reads, saver._page_checkpoint, config)
    if row is None:
        return
    thread, checkpoint_id, pending, name, spans = row
    while True:
        messages = (
            await loop.run_in_executor(saver.reads, saver._read_page, thread, name, spans, limit)
            if spans
            else []
        )
        page = MessagePage(messages, checkpoint_id, bool(spans), pending)
        yield page
        if not page.has_more:
            return


def _prepare(saver: ChatSaver) -> None:
    folder = saver.database.parent
    saver.log = MessageLog(folder, saver.serde)
    with closing(sqlite3.connect(saver.database)) as db:
        db.executescript(SCHEMA + chat_cleanup.SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            cleanup(db, folder)
            names = db.execute("SELECT name FROM files UNION SELECT name FROM garbage")
            known = {r[0] for r in names}
            for path in folder.glob("*.jsonl"):
                if path.name not in known:
                    logger.warning("Keeping unindexed chat file %s", path)


@asynccontextmanager
async def open_chat_store(state_dir: Path) -> AsyncIterator[ChatSaver]:
    """Open the store in the state directory's `chats/`, the index beside its logs."""
    path = state_dir / "chats" / "runtime_lg_checkpoints.sqlite"
    if path.resolve() != state_dir.resolve() / "chats" / path.name:
        raise ValueError("Linked chat database or directory")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    async with ChatSaver.from_conn_string(str(path)) as opened:
        saver = cast(ChatSaver, opened)
        saver.path = saver.database = path
        await saver.setup()
        await saver.conn.execute(f"PRAGMA journal_size_limit = {WAL_LIMIT}")
        await asyncio.to_thread(_prepare, saver)
        # Reuse one reader across the sidebar's short lookups. On cancellation finish
        # outstanding reads before closing their connection.
        with (
            closing(sqlite3.connect(path, check_same_thread=False)) as reader,
            ThreadPoolExecutor(max_workers=1) as reads,
        ):
            saver.reader, saver.reads = reader, reads
            # A short-lived wake session can disappear before its last prune finishes.
            prunes: set[asyncio.Task[None]] = set()
            saver._prunes = prunes
            try:
                yield saver
            finally:
                saver._prunes = None
                if prunes:
                    pending = asyncio.gather(*prunes, return_exceptions=True)
                    try:
                        await asyncio.shield(pending)
                    except asyncio.CancelledError:
                        await pending
                        raise
