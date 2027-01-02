"""Chat-local evidence for ordinary files. Callers hold the publication lock throughout."""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from time import time as now

from . import chat_cleanup, private_history


@dataclass(frozen=True)
class FileRequest:
    """A chat owns its children even when they finish during another turn."""

    state: Path
    chat: str
    key: str
    generation: str | None = field(default=None, hash=False)
    fresh: bool = field(default=False, compare=False)
    epoch: int = field(init=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "epoch", _epochs.get((self.state, self.chat), 0))

    def checkpoint(self, generation: str) -> None:
        # Only the original request's committed checkpoint can bind its children.
        with _lock:
            if not self.fresh or self.generation is not None:
                return
            object.__setattr__(self, "generation", generation)
        start_request(self)

    def check_live(self) -> None:
        key = (self.state, self.chat)
        if key in _deleting or self.epoch != _epochs.get(key, 0):
            raise ValueError("Conversation deletion in progress")

    @contextmanager
    def bind(self) -> Iterator[None]:
        token = current_request.set(self)
        try:
            yield
        finally:
            current_request.reset(token)


current_request: ContextVar[FileRequest | None] = ContextVar("file_request", default=None)

_MAX_DATABASE = 5 * 1024**3
LIMIT = _MAX_DATABASE
_RESERVE = 1024**3
_LIFETIME = 30 * 86400
_ERRORS = (OSError, sqlite3.Error, OverflowError)
_PROTECTED = "status IN ('restore', 'reverse', 'prepared')"


class _NoRoom(OSError):
    pass


@dataclass
class Coverage:
    writer: str = ""
    uncovered: bool = False
    saved: bool = False
    rows: list[int] = field(default_factory=list)
    outcome: str = "unknown"
    omissions: list[str] = field(default_factory=list)

    def miss(self, path: Path, reason: str) -> None:
        self.uncovered = True
        self.omissions.append(f"{path.name} ({reason})")


_tracking: ContextVar[Coverage | None] = ContextVar("coverage", default=None)


@contextmanager
def track(writer: str = "") -> Iterator[Coverage]:
    coverage = Coverage(writer)
    token = _tracking.set(coverage)
    try:
        yield coverage
    except BaseException:
        coverage.outcome = "error"
        raise
    finally:
        _tracking.reset(token)
        owner = current_request.get()
        if owner and coverage.rows and coverage.outcome != "unknown":
            with suppress(*_ERRORS), _write(owner.state) as db:
                db.executemany(
                    "UPDATE saves SET tool_outcome=? WHERE id=? AND chat=? "
                    "AND request=? AND generation=?",
                    [
                        (coverage.outcome, row, owner.chat, owner.key, owner.generation)
                        for row in coverage.rows
                    ],
                )


ORDINARY = frozenset(
    """
    Write Edit MultiEdit CopyFile
    WriteDocument AddDocumentChart AddDocumentImage InsertDocumentText DeleteDocumentText
    ReplaceDocumentText AcceptTrackedChanges RejectTrackedChanges EditDocumentReview
    EditDocumentStructure EmbedDocumentFile InsertWordDesign
    WriteCells EditSpreadsheet RecalculateSpreadsheet WritePdf EditPdf
""".split()
)


@contextmanager
def staged(path: Path, draft: Path, *, exclusive: bool = False) -> Iterator[None]:
    # Internal state, script publications and grouped documents can use the same low-level
    # replace helpers. Only an ordinary writer's own file belongs to its request.
    coverage = _tracking.get()
    owner = current_request.get()
    if (
        coverage is None
        or owner is None
        or path.is_relative_to(owner.state)
        or coverage.writer not in ORDINARY
        or path.name.startswith(".coscribe-")
        or path.suffix.lower() in {".pptx", ".pptm", ".potx"}
    ):
        yield
        return
    with publication(path, draft, exclusive=exclusive):
        yield


def free(root: Path) -> int:
    return shutil.disk_usage(root).free


def _hash(path: Path) -> str | None:
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        return None


def _headroom(root: Path, pages: int, growth: int = 0) -> None:
    # Allow a rollback journal of the existing pages plus page headers, new B-tree
    # pages, and a small transaction margin. Other applications can still consume space.
    allowance = pages + growth
    if free(root) < _RESERVE + allowance + allowance // 8 + 256 * 1024:
        raise _NoRoom("File history would consume reserved space")


@contextmanager
def _truncate(db: sqlite3.Connection) -> Iterator[None]:
    yield
    if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
        raise OSError("File history cleanup is pending")


@contextmanager
def _write(root: Path) -> Iterator[sqlite3.Connection]:
    path = private_history.database(root)
    folder = private_history.register(root)
    _headroom(root, 0)
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.resolve() != folder or any(
        path.with_name(path.name + suffix).is_symlink()
        for suffix in ("", "-wal", "-shm", "-journal")
    ):
        raise OSError("File history is unavailable")
    with closing(sqlite3.connect(path, timeout=1)) as db, _truncate(db), db:
        db.execute("PRAGMA auto_vacuum=FULL")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={_MAX_DATABASE // page_size}")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        _headroom(root, page_size * db.execute("PRAGMA page_count").fetchone()[0])
        db.execute("""CREATE TABLE IF NOT EXISTS saves (
            id INTEGER PRIMARY KEY AUTOINCREMENT, chat TEXT, request TEXT, path TEXT,
            generation TEXT NOT NULL,
            kind TEXT, prior TEXT, expected TEXT, actual TEXT, status TEXT,
            gap INTEGER, created REAL, active INTEGER, bytes INTEGER,
            tool_outcome TEXT DEFAULT 'unknown', writer TEXT,
            reason TEXT NOT NULL DEFAULT 'publication unfinished')""")
        db.execute("""CREATE TABLE IF NOT EXISTS chunks (
            save INTEGER REFERENCES saves(id) ON DELETE CASCADE, part INTEGER,
            original BLOB NOT NULL, PRIMARY KEY(save, part)) WITHOUT ROWID""")
        db.execute("CREATE INDEX IF NOT EXISTS chain ON saves(path, id)")
        db.execute("CREATE INDEX IF NOT EXISTS owner ON saves(chat, generation, request)")
        yield db
        _headroom(root, 0)


def _room(db: sqlite3.Connection, root: Path, needed: int) -> None:
    # A request's intermediate saves need its first copy, so retire the whole chain together.
    used = db.execute("SELECT coalesce(sum(bytes),0) FROM saves").fetchone()[0]
    candidates = db.execute(
        f"""SELECT chat, request, generation, max(created), coalesce(sum(bytes),0)
            FROM saves GROUP BY chat, request, generation
            HAVING max(active)=0 AND max({_PROTECTED})=0
            ORDER BY max(created)"""
    ).fetchall()
    for chat, request, generation, last, size in candidates:
        if last > now() - _LIFETIME and used + needed <= LIMIT:
            break
        if (root, chat) in _deleting or _writing(root, chat, request, generation):
            continue
        db.execute(
            "DELETE FROM saves WHERE chat=? AND request=? AND generation IS ?",
            (chat, request, generation),
        )
        used -= size
    if used + needed > LIMIT:
        raise _NoRoom("No room for a verified earlier file")


def _stored_digest(db: sqlite3.Connection, row: int) -> str:
    digest = hashlib.sha256()
    for (chunk,) in db.execute("SELECT original FROM chunks WHERE save=? ORDER BY part", (row,)):
        digest.update(chunk)
    return digest.hexdigest()


def _store(db: sqlite3.Connection, row: int, path: Path, size: int, prior: str) -> None:
    # Limit memory and avoid rewriting the original whenever the save status changes.
    with path.open("rb") as src:
        remaining = size
        part = 0
        while remaining:
            chunk = src.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise OSError("Earlier file became shorter")
            db.execute("INSERT INTO chunks VALUES(?,?,?)", (row, part, chunk))
            remaining -= len(chunk)
            part += 1
        if src.read(1) or _stored_digest(db, row) != prior:
            raise OSError("Earlier bytes changed")


class _UnknownOrigin(OSError):
    pass


def _prepare(owner: FileRequest, path: Path, draft: Path) -> tuple[int, str | None, str, bool]:
    name = os.path.normcase(str(path.absolute()))
    prior, expected = _hash(path), _hash(draft)
    if free(owner.state) <= _RESERVE:
        raise _NoRoom("Reserved space")
    if expected is None:
        raise OSError("File history unavailable")
    generation = owner.generation
    if not generation or generation != chat_cleanup.generation(owner.state, owner.chat):
        raise _UnknownOrigin
    with _write(owner.state) as db:
        if owner.epoch != _epochs.get((owner.state, owner.chat), 0):
            raise _UnknownOrigin
        last = db.execute(
            "SELECT chat, request, actual, status,generation FROM saves "
            "WHERE path=? ORDER BY id DESC LIMIT 1",
            (name,),
        ).fetchone()
        same = bool(last and last[:2] == (owner.chat, owner.key) and last[4] == generation)
        gap = bool(
            last
            and (
                last[0] != owner.chat
                or last[4] != generation
                or last[2] is None
                or last[2] != prior
                or (same and last[3] in ("conflict", "uncertain"))
            )
        )
        if same and not gap:
            first = db.execute(
                """SELECT id,prior FROM saves WHERE chat=? AND request=? AND path=?
                   AND generation IS ? AND bytes IS NOT NULL ORDER BY id DESC LIMIT 1""",
                (owner.chat, owner.key, name, generation),
            ).fetchone()
            if first and _stored_digest(db, first[0]) != first[1]:
                gap = True
                db.execute(
                    "UPDATE saves SET status='uncertain', reason='copy damaged' WHERE id=?",
                    (first[0],),
                )
        keep = prior is not None and (not last or last[:2] != (owner.chat, owner.key) or gap)
        size = path.stat().st_size if keep else 0
        if size > LIMIT:
            raise _NoRoom("File history would consume reserved space")
        _headroom(owner.state, private_history.database(owner.state).stat().st_size, size)
        _room(db, owner.state, size)
        row = db.execute(
            """INSERT INTO saves(chat,request,path,kind,prior,expected,status,gap,created,
                                        active,bytes,writer,generation)
               VALUES(?,?,?,?,?,?,'prepared',?,?,1,?,?,?)""",
            (
                owner.chat,
                owner.key,
                name,
                "create" if prior is None else "change",
                prior,
                expected,
                gap,
                now(),
                size if keep else None,
                (_tracking.get() or Coverage()).writer,
                generation,
            ),
        ).lastrowid
        assert row is not None
        if keep and prior is not None:
            _store(db, row, path, size, prior)
        if free(owner.state) < _RESERVE:
            raise _NoRoom("File history would consume reserved space")
        if generation != chat_cleanup.generation(owner.state, owner.chat):
            raise _UnknownOrigin
    return row, prior, expected, gap


@contextmanager
def publication(path: Path, draft: Path, *, exclusive: bool = False) -> Iterator[None]:
    owner, coverage = current_request.get(), _tracking.get() or Coverage()
    if owner is None:
        coverage.uncovered = True
        yield
        return
    with operation(owner, publishing=True):
        with _publish(owner, coverage, path, draft, exclusive):
            yield


@contextmanager
def _publish(
    owner: FileRequest, coverage: Coverage, path: Path, draft: Path, exclusive: bool
) -> Iterator[None]:
    try:
        row, prior, expected, gap = _prepare(owner, path, draft)
    except _ERRORS as exc:
        reason = (
            "insufficient space / 空间不足"
            if isinstance(exc, _NoRoom)
            else "history preparation failed / 无法准备历史记录"
        )
        if isinstance(exc, _UnknownOrigin):
            reason = "request origin unavailable / 无法确认请求来源"
        coverage.miss(path, reason)
        yield
        return
    coverage.rows.append(row)
    succeeded = False
    try:
        # Only the publisher decides whether the ordinary edit can proceed.
        yield
        succeeded = True
    finally:
        try:
            actual = _hash(path)
        except _ERRORS:
            actual = None
        if gap or actual not in (None, prior, expected):
            status, reason = "conflict", "history discontinuity or another writer"
        elif actual is None:
            status, reason = "uncertain", "missing or unreadable after save"
        elif actual == prior:
            status, reason = "not changed", "original digest unchanged"
        elif not succeeded:
            status, reason = "uncertain", "publication did not return"
        else:
            status = "kept, not proven"
            reason = "creation only" if exclusive and prior is None else "displacement unproven"
        try:
            with _write(owner.state) as db:
                changed = db.execute(
                    "UPDATE saves SET actual=?, status=?, reason=? WHERE id=? AND generation=?",
                    (actual, status, reason, row, owner.generation),
                ).rowcount
            coverage.saved |= status == "kept, not proven" and changed == 1
            if changed != 1:
                coverage.miss(path, "record unavailable / 记录不可用")
            elif status != "kept, not proven":
                coverage.miss(
                    path,
                    {
                        "conflict": "conflict / 版本冲突",
                        "uncertain": "uncertain / 状态不确定",
                        "not changed": "not changed / 未更改",
                    }[status],
                )
        except _ERRORS:
            coverage.miss(path, "history update failed / 历史记录更新失败")


_lock = threading.Lock()
_writers: dict[FileRequest, int] = {}
_parked: set[FileRequest] = set()


_deleting: set[tuple[Path, str]] = set()
_epochs: dict[tuple[Path, str], int] = {}
_operations: dict[tuple[Path, str], int] = {}


@contextmanager
def operation(owner: FileRequest, *, publishing: bool = False) -> Iterator[None]:
    key = (owner.state, owner.chat)
    with _lock:
        if not publishing or key in _deleting:
            owner.check_live()
        _operations[key] = _operations.get(key, 0) + 1
    try:
        yield
    finally:
        with _lock:
            _operations[key] -= 1
            if not _operations[key]:
                del _operations[key]


def closing_chat(root: Path, chat: str) -> bool:
    return (root, chat) in _deleting


def resume_generation(root: Path, chat: str, checkpoint: str | None) -> str | None:
    if checkpoint:
        with suppress(*_ERRORS):
            return chat_cleanup.generation(root, chat, checkpoint)
    return None


def _writing(root: Path, chat: str, request: str, generation: str | None) -> bool:
    return any(
        (o.state, o.chat, o.key, o.generation) == (root, chat, request, generation)
        for o in _writers.copy()
    )


def start_request(owner: FileRequest) -> None:
    # Called only after the chat accepts a fresh turn, never on resume. A previous
    # paused turn cannot be superseded while its approval is pending. Keep live
    # children and all unresolved publication/recovery rows independently protected.
    if not exists(owner.state):
        return
    with _lock, suppress(*_ERRORS), _write(owner.state) as db:
        if not owner.generation or closing_chat(owner.state, owner.chat):
            return
        for (key,) in db.execute(
            "SELECT DISTINCT request FROM saves WHERE chat=? AND generation=? AND active=1",
            (owner.chat, owner.generation),
        ).fetchall():
            if key != owner.key and not _writing(owner.state, owner.chat, key, owner.generation):
                db.execute(
                    "UPDATE saves SET active=0 WHERE chat=? AND request=? AND generation=?",
                    (owner.chat, key, owner.generation),
                )
        _room(db, owner.state, 0)


def retain(owner: FileRequest) -> None:
    with _lock:
        owner.check_live()
        _writers[owner] = _writers.get(owner, 0) + 1


def release(owner: FileRequest, paused: bool | None = None) -> None:
    with _lock:
        if paused is True:
            _parked.add(owner)
        elif paused is False:
            _parked.discard(owner)
        _writers[owner] -= 1
        if _writers[owner] == 0:
            del _writers[owner]
            if owner not in _parked:
                finish(owner)
            _parked.discard(owner)


def exists(root: Path) -> bool:
    return private_history.database(root).exists()


def finish(owner: FileRequest) -> None:
    if exists(owner.state):
        with suppress(*_ERRORS), _write(owner.state) as db:
            db.execute(
                "UPDATE saves SET active=0 WHERE chat=? AND request=? AND generation=?",
                (owner.chat, owner.key, owner.generation),
            )


def usage(root: Path) -> int:
    if not exists(root):
        return 0
    with _write(root) as db:
        _room(db, root, 0)
        return sum(
            size
            for row, digest, size in db.execute(
                "SELECT id,prior,bytes FROM saves WHERE bytes IS NOT NULL"
            )
            if _stored_digest(db, row) == digest
        )


def _blocked(db: sqlite3.Connection, chat: str, generation: str | None) -> str | None:
    rows = db.execute(
        f"""SELECT DISTINCT path FROM saves WHERE chat=?
        AND (generation=? OR generation IS NULL OR ? IS NULL) AND ({_PROTECTED}) ORDER BY path""",
        (chat, generation, generation),
    ).fetchall()
    if rows:
        names = ", ".join(Path(path).name for (path,) in rows)
        return f"File work is unfinished. Earlier copies kept for {names}."
    return None


def deletion_blocker(root: Path, chat: str) -> str | None:
    # An explicit deletion after restart can remove a parked request's copies.
    # A live child must finish first, even if it has not published its first save.
    with _lock:
        if (root, chat) in _operations or any(
            owner.chat == chat and owner.state == root for owner in _writers
        ):
            return "A file request is running. Wait for it to finish before deleting this chat."
    if not exists(root):
        return None
    try:
        with _write(root) as db:
            return _blocked(db, chat, chat_cleanup.generation(root, chat))
    except _ERRORS:
        return "File history could not be checked. The conversation was kept."


def begin_delete(root: Path, chat: str) -> None:
    with _lock:
        if (
            closing_chat(root, chat)
            or (root, chat) in _operations
            or any(o.state == root and o.chat == chat for o in _writers)
        ):
            raise OSError("A file request is running")
        _deleting.add((root, chat))


def end_delete(root: Path, chat: str, deleted: bool) -> None:
    with _lock:
        if deleted:
            _epochs[root, chat] = _epochs.get((root, chat), 0) + 1
        _deleting.discard((root, chat))


def pending_deletions(root: Path) -> set[str]:
    return {r.chat for r in chat_cleanup.pending(root) if not chat_cleanup.generation(root, r.chat)}


def delete(root: Path, chat: str, generation: str | None = None) -> None:
    if exists(root):
        with _write(root) as db:
            if db.execute(
                f"SELECT 1 FROM saves WHERE chat=? AND generation IS ? AND ({_PROTECTED})",
                (chat, generation),
            ).fetchone():
                raise OSError("File work is unfinished")
            db.execute("DELETE FROM saves WHERE chat=? AND generation IS ?", (chat, generation))


def belongs(root: Path, row: int, chat: str) -> bool:
    with suppress(*_ERRORS), _write(root) as db:
        generation = chat_cleanup.generation(root, chat)
        return bool(
            generation
            and db.execute(
                "SELECT 1 FROM saves WHERE id=? AND chat=? AND generation=?",
                (row, chat, generation),
            ).fetchone()
        )
    return False


def interrupted(root: Path) -> list[tuple[int, str, Path]]:
    if exists(root):
        with suppress(*_ERRORS), _write(root) as db:
            return [
                (row, chat, Path(name))
                for row, chat, name in db.execute(
                    "SELECT id,chat,path FROM saves WHERE status='prepared'"
                )
            ]
    return []


def settle(root: Path, row: int, chat: str, path: Path, *, readable: bool, paused: bool) -> None:
    """At startup only. An observation cannot prove publication or tool success."""
    actual = None
    if readable:
        with suppress(OSError):
            if path.is_file():
                actual = _hash(path)
    with suppress(*_ERRORS), _write(root) as db:
        record = db.execute(
            """SELECT prior,expected,gap,bytes,request,generation FROM saves
               WHERE id=? AND chat=? AND path=? AND status='prepared'""",
            (row, chat, str(path)),
        ).fetchone()
        if record is None:
            return
        prior, expected, gap, size, request, generation = record
        newer = db.execute("SELECT 1 FROM saves WHERE path=? AND id>?", (str(path), row))
        if actual is None:
            status, reason = "uncertain", "restart readback unavailable"
        elif size is not None and _stored_digest(db, row) != prior:
            status, reason = "uncertain", "copy damaged"
        elif gap or newer.fetchone() or actual not in (prior, expected):
            status, reason = "conflict", "restart discontinuity or another writer"
        elif actual == prior:
            status, reason = "not changed", "original digest at restart"
        else:
            status, reason = "kept, not proven", "expected digest at restart only"
        db.execute(
            "UPDATE saves SET actual=?,status=?,reason=? WHERE id=?",
            (actual, status, reason, row),
        )
        # A newer chat's pending approval cannot protect a different generation.
        if paused and generation:
            current = chat_cleanup.generation(root, chat)
            paused = not current or current == generation
        if not paused:
            # Retire earlier saves of this interrupted turn together. Any remaining
            # prepared row still protects the entire group from eviction.
            db.execute(
                "UPDATE saves SET active=0 WHERE chat=? AND request=? AND generation=?",
                (chat, request, generation),
            )


def clear_idle(root: Path) -> dict[str, int]:
    """Remove only complete inactive groups. Never unlink the database or its journal."""
    if not exists(root):
        return {"freed": 0, "files": 0, "left": 0}
    path = private_history.database(root)
    before = path.stat().st_size
    count = 0
    with _lock, _write(root) as db:
        groups = db.execute(
            f"""SELECT chat,request,generation,count(bytes) FROM saves
                GROUP BY chat,request,generation HAVING max(active)=0 AND max({_PROTECTED})=0"""
        ).fetchall()
        for chat, request, generation, copies in groups:
            if not _writing(root, chat, request, generation):
                db.execute(
                    "DELETE FROM saves WHERE chat=? AND request=? AND generation IS ?",
                    (chat, request, generation),
                )
                count += copies
        left = db.execute("SELECT count(bytes) FROM saves").fetchone()[0]
    return {"freed": max(0, before - path.stat().st_size), "files": count, "left": left}
