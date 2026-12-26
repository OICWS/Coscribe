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
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from copy import deepcopy
from pathlib import Path
from typing import Any, BinaryIO, cast
from uuid import uuid4

from langchain_core.messages import BaseMessage, message_to_dict, messages_from_dict
from langgraph.checkpoint.base import get_checkpoint_metadata
from langgraph.checkpoint.serde.base import SerializerProtocol

from ..state_files import UnreadableChat
from .checkpoint_store import WAL_LIMIT, BoundedSqliteSaver

logger = logging.getLogger(__name__)
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(thread TEXT PRIMARY KEY,name TEXT,end INT,ranges TEXT);
CREATE TABLE IF NOT EXISTS lines(thread TEXT,n INT,pos INT,size INT,digest BLOB,
    PRIMARY KEY(thread,n)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS garbage(name TEXT PRIMARY KEY);
"""
Ranges = list[list[int]]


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


def _open(path: Path, mode: str) -> BinaryIO:
    for delay in (0.02, 0.04, 0.06, 0.08):
        try:
            return cast(BinaryIO, path.open(mode))
        except PermissionError:
            time.sleep(delay)
    return cast(BinaryIO, path.open(mode))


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
        if _decode(serde, json.loads(encoded)) == msg:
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


class ChatSaver(BoundedSqliteSaver):
    database: Path
    log: MessageLog
    reader: sqlite3.Connection
    reads: ThreadPoolExecutor

    def _write(self, config: Any, cp: Any, metadata: Any, drop: str | None) -> Any:
        c = config["configurable"]
        thread, ns = str(c["thread_id"]), c["checkpoint_ns"]
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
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
        return {"configurable": dict(thread_id=thread, checkpoint_ns=ns, checkpoint_id=cp["id"])}

    async def _save(self, config: Any, checkpoint: Any, metadata: Any, drop: str | None) -> Any:
        task = asyncio.create_task(
            asyncio.to_thread(self._write, config, checkpoint, metadata, drop)
        )
        try:
            return await asyncio.shield(task)
        except BaseException:
            # Cancellation must not let a second writer use an uncommitted index.
            try:
                await task
            finally:
                self.log.cache.clear()
            raise

    def _load(self, result: Any) -> Any:
        if result:
            thread = result.config["configurable"]["thread_id"]
            try:
                restore(self.reader, self.log.folder, self.serde, thread, result.checkpoint)
            except FileNotFoundError as exc:
                raise UnreadableChat("This chat’s message file is missing.") from exc
            except (OSError, ValueError, TypeError, LookupError) as exc:
                raise UnreadableChat("This chat’s message file is damaged or unreadable.") from exc
        return result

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

    def _delete(self, thread: str) -> None:
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                discard(db, thread)
            with db:
                cleanup(db, self.log.folder)

    async def adelete_thread(self, thread_id: str) -> None:
        async with self.lock:
            await asyncio.to_thread(self._delete, thread_id)
            self._recent.pop(thread_id, None)
            self._bounded.pop(thread_id, None)


def _prepare(saver: ChatSaver) -> None:
    folder = saver.database.parent
    saver.log = MessageLog(folder, saver.serde)
    with closing(sqlite3.connect(saver.database)) as db:
        db.executescript(SCHEMA)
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
            yield saver
