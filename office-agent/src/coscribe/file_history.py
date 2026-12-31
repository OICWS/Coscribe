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


@dataclass(frozen=True)
class FileRequest:
    """A chat owns its children even when they finish during another turn."""

    state: Path
    chat: str
    key: str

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
_DB = "file-history.sqlite"
_PROTECTED = "status IN ('restore', 'reverse', 'prepared')"


@dataclass
class Coverage:
    writer: str = ""
    uncovered: bool = False
    saved: bool = False
    rows: list[int] = field(default_factory=list)
    outcome: str = "unknown"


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
                    "UPDATE saves SET tool_outcome=? WHERE id=? AND chat=? AND request=?",
                    [(coverage.outcome, row, owner.chat, owner.key) for row in coverage.rows],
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
        raise OSError("File history would consume reserved space")


@contextmanager
def _write(root: Path) -> Iterator[sqlite3.Connection]:
    path = root / _DB
    if path.is_symlink():
        raise OSError("File history is unavailable")
    _headroom(root, 0)
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("PRAGMA auto_vacuum=FULL")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={_MAX_DATABASE // page_size}")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        _headroom(root, page_size * db.execute("PRAGMA page_count").fetchone()[0])
        db.execute("""CREATE TABLE IF NOT EXISTS saves (
            id INTEGER PRIMARY KEY AUTOINCREMENT, chat TEXT, request TEXT, path TEXT,
            kind TEXT, prior TEXT, expected TEXT, actual TEXT, status TEXT,
            gap INTEGER, created REAL, active INTEGER, bytes INTEGER,
            tool_outcome TEXT DEFAULT 'unknown', writer TEXT,
            reason TEXT NOT NULL DEFAULT 'publication unfinished')""")
        db.execute("""CREATE TABLE IF NOT EXISTS chunks (
            save INTEGER REFERENCES saves(id) ON DELETE CASCADE, part INTEGER,
            original BLOB NOT NULL, PRIMARY KEY(save, part)) WITHOUT ROWID""")
        db.execute("CREATE INDEX IF NOT EXISTS chain ON saves(path, id)")
        db.execute("CREATE INDEX IF NOT EXISTS owner ON saves(chat, request)")
        yield db
        _headroom(root, 0)


def _room(db: sqlite3.Connection, root: Path, needed: int) -> None:
    # A request's intermediate saves need its first copy, so retire the whole chain together.
    used = db.execute("SELECT coalesce(sum(bytes),0) FROM saves").fetchone()[0]
    candidates = db.execute(
        f"""SELECT chat, request, max(created), coalesce(sum(bytes),0)
            FROM saves GROUP BY chat, request HAVING max(active)=0 AND max({_PROTECTED})=0
            ORDER BY max(created)"""
    ).fetchall()
    for chat, request, last, size in candidates:
        if last > now() - _LIFETIME and used + needed <= LIMIT:
            break
        if _marker(root, chat).exists():
            continue
        db.execute("DELETE FROM saves WHERE chat=? AND request=?", (chat, request))
        used -= size
    if used + needed > LIMIT:
        raise OSError("No room for a verified earlier file")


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


def _prepare(owner: FileRequest, path: Path, draft: Path) -> tuple[int, str | None, str, bool]:
    name = os.path.normcase(str(path.absolute()))
    prior, expected = _hash(path), _hash(draft)
    if expected is None or free(owner.state) <= _RESERVE:
        raise OSError("File history unavailable")
    with _write(owner.state) as db:
        last = db.execute(
            "SELECT chat, request, actual, status FROM saves WHERE path=? ORDER BY id DESC LIMIT 1",
            (name,),
        ).fetchone()
        same = bool(last and last[:2] == (owner.chat, owner.key))
        gap = bool(
            last
            and (
                last[0] != owner.chat
                or last[2] is None
                or last[2] != prior
                or (same and last[3] in ("conflict", "uncertain"))
            )
        )
        if same and not gap:
            first = db.execute(
                """SELECT id,prior FROM saves WHERE chat=? AND request=? AND path=?
                   AND bytes IS NOT NULL ORDER BY id DESC LIMIT 1""",
                (owner.chat, owner.key, name),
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
            raise OSError("File history would consume reserved space")
        _headroom(owner.state, (owner.state / _DB).stat().st_size, size)
        _room(db, owner.state, size)
        row = db.execute(
            """INSERT INTO saves(chat,request,path,kind,prior,expected,status,gap,created,
                                        active,bytes,writer)
               VALUES(?,?,?,?,?,?,'prepared',?,?,1,?,?)""",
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
            ),
        ).lastrowid
        assert row is not None
        if keep and prior is not None:
            _store(db, row, path, size, prior)
        if free(owner.state) < _RESERVE:
            raise OSError("File history would consume reserved space")
    return row, prior, expected, gap


@contextmanager
def publication(path: Path, draft: Path, *, exclusive: bool = False) -> Iterator[None]:
    owner, coverage = current_request.get(), _tracking.get() or Coverage()
    if owner is None:
        coverage.uncovered = True
        yield
        return
    try:
        row, prior, expected, gap = _prepare(owner, path, draft)
    except _ERRORS:
        coverage.uncovered = True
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
                    "UPDATE saves SET actual=?, status=?, reason=? WHERE id=?",
                    (actual, status, reason, row),
                ).rowcount
            coverage.saved |= status == "kept, not proven" and changed == 1
            coverage.uncovered |= status != "kept, not proven" or changed != 1
        except _ERRORS:
            coverage.uncovered = True


_lock = threading.Lock()
_writers: dict[FileRequest, int] = {}
_parked: set[FileRequest] = set()


def _marker(root: Path, chat: str) -> Path:
    return root / (hashlib.sha256(chat.encode()).hexdigest() + ".chat-cleanup")


def start_request(owner: FileRequest) -> None:
    # Called only after the chat accepts a fresh turn, never on resume. A previous
    # paused turn cannot be superseded while its approval is pending. Keep live
    # children and all unresolved publication/recovery rows independently protected.
    if not exists(owner.state):
        return
    with _lock, suppress(*_ERRORS), _write(owner.state) as db:
        if _marker(owner.state, owner.chat).exists():
            return
        for (key,) in db.execute(
            "SELECT DISTINCT request FROM saves WHERE chat=? AND active=1", (owner.chat,)
        ).fetchall():
            if key != owner.key and FileRequest(owner.state, owner.chat, key) not in _writers:
                db.execute(
                    "UPDATE saves SET active=0 WHERE chat=? AND request=?", (owner.chat, key)
                )
        _room(db, owner.state, 0)


def retain(owner: FileRequest) -> None:
    with _lock:
        if _marker(owner.state, owner.chat).exists():
            raise ValueError("Chat deletion is unfinished. Retry deletion first.")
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
    return (root / _DB).exists()


def finish(owner: FileRequest) -> None:
    if exists(owner.state):
        with suppress(*_ERRORS), _write(owner.state) as db:
            db.execute(
                "UPDATE saves SET active=0 WHERE chat=? AND request=?", (owner.chat, owner.key)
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


def _blocked(db: sqlite3.Connection, chat: str) -> str | None:
    rows = db.execute(
        f"SELECT DISTINCT path FROM saves WHERE chat=? AND ({_PROTECTED}) ORDER BY path", (chat,)
    ).fetchall()
    if rows:
        names = ", ".join(Path(path).name for (path,) in rows)
        return f"File work is unfinished. Earlier copies kept for {names}."
    return None


def deletion_blocker(root: Path, chat: str) -> str | None:
    # An explicit deletion after restart can remove a parked request's copies.
    # A live child must finish first, even if it has not published its first save.
    with _lock:
        if any(owner.chat == chat and owner.state == root for owner in _writers):
            return "A file request is running. Wait for it to finish before deleting this chat."
    if not exists(root):
        return None
    try:
        with _write(root) as db:
            return _blocked(db, chat)
    except _ERRORS:
        return "File history could not be checked. The conversation was kept."


def _admission(chat: str, checkpoint: str | None) -> bytes:
    return f"{chat}\n{checkpoint or 'no-checkpoint'}".encode()


def begin_delete(root: Path, chat: str, checkpoint: str | None) -> bool:
    # The marker survives checkpoint removal. Retrying the same delete resumes cleanup.
    marker = _marker(root, chat)
    with _lock:
        if any(owner.chat == chat and owner.state == root for owner in _writers):
            raise OSError("A file request is running")
        if marker.exists():
            if checkpoint and marker.read_bytes() != _admission(chat, checkpoint):
                raise OSError("Cleanup belongs to a different conversation")
            return True
        draft = marker.with_suffix(".chat-cleanup.tmp")
        try:
            with draft.open("wb") as stream:
                stream.write(_admission(chat, checkpoint))
                stream.flush()
                os.fsync(stream.fileno())
            draft.replace(marker)
        finally:
            draft.unlink(missing_ok=True)
    return False


def cancel_admission(root: Path, chat: str, checkpoint: str | None) -> None:
    """Cancel only while the exact original checkpoint is still present."""
    marker = _marker(root, chat)
    with _lock:
        if marker.read_bytes() == _admission(chat, checkpoint):
            marker.unlink()


def started_without_checkpoint(root: Path, chat: str) -> bool:
    return _marker(root, chat).read_bytes() == _admission(chat, None)


def pending_deletions(root: Path) -> set[str]:
    chats = set()
    for path in root.glob("*.chat-cleanup"):
        with suppress(FileNotFoundError):
            if path.is_symlink():
                continue
            chat = path.read_text(encoding="utf-8").partition("\n")[0]
            if path == _marker(root, chat):
                chats.add(chat)
    return chats


def record_retention(root: Path, chat: str) -> None:
    with _marker(root, chat).open("ab") as stream:
        stream.write(b"\nretained")
        stream.flush()
        os.fsync(stream.fileno())


def retention_confirmed(root: Path, chat: str) -> bool:
    data = _marker(root, chat).read_bytes()
    parts = data.split(b"\n")
    return (
        len(parts) == 3
        and parts[0] == chat.encode("utf-8")
        and parts[1] not in {b"", b"no-checkpoint"}
        and parts[2] == b"retained"
    )


def delete(root: Path, chat: str) -> None:
    if exists(root):
        with _write(root) as db:
            if reason := _blocked(db, chat):
                raise OSError(reason)
            db.execute("DELETE FROM saves WHERE chat=?", (chat,))
    _marker(root, chat).unlink(missing_ok=True)
