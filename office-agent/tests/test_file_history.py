"""Only synthetic local files, with tiny limits to exercise eviction."""

import hashlib
import sqlite3
from pathlib import Path

import pytest

from coscribe import file_history


def known_request(state: Path, chat: str, key: str) -> file_history.FileRequest:
    from coscribe import chat_cleanup

    path = chat_cleanup.database(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS files(thread PRIMARY KEY,name)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints(thread_id PRIMARY KEY,"
            "checkpoint_ns,checkpoint_id)"
        )
        db.execute(
            "INSERT OR IGNORE INTO files VALUES(?,?)", (chat, "sample-" + "a" * 32 + ".jsonl")
        )
        db.execute("INSERT OR IGNORE INTO checkpoints VALUES(?,'','one')", (chat,))
    return file_history.FileRequest(state, chat, key, chat_cleanup.generation(state, chat))


def save(owner: file_history.FileRequest, target: Path, content: bytes) -> None:
    draft = target.with_suffix(".stage")
    draft.write_bytes(content)
    with owner.bind(), file_history.publication(target, draft):
        draft.replace(target)


def rows(root: Path) -> list[tuple]:
    with sqlite3.connect(root / "file-history" / "file-history.sqlite") as db:
        records = []
        for *fields, row, size in db.execute(
            "SELECT chat,request,path,prior,expected,actual,status,id,bytes FROM saves ORDER BY id"
        ):
            content = b"".join(
                chunk
                for (chunk,) in db.execute(
                    "SELECT original FROM chunks WHERE save=? ORDER BY part", (row,)
                )
            )
            records.append((*fields, content if size is not None else None))
        return records


def test_chain_and_gap(tmp_path: Path) -> None:
    owner = known_request(tmp_path, "a", "1")
    target = tmp_path / "note.txt"
    target.write_bytes(b"first")
    for data in (b"one", b"two", b"three"):
        save(owner, target, data)
    target.write_bytes(b"external")
    save(owner, target, b"four")
    records = rows(tmp_path)
    assert [r[-1] for r in records] == [b"first", None, None, b"external"]
    assert [r[-2] for r in records] == ["kept, not proven"] * 3 + ["conflict"]
    for row in records:
        assert row[4] == row[5]
        if row[-1] is not None:
            assert hashlib.sha256(row[-1]).hexdigest() == row[3]


def test_eviction_protects_active_and_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(file_history, "LIMIT", 6)
    for name in ("active", "restore", "reverse", "done", "new"):
        owner = known_request(tmp_path, name, "1")
        path = tmp_path / name
        path.write_bytes(b"ab")
        save(owner, path, b"cd")
        if name in {"restore", "reverse"}:
            with sqlite3.connect(tmp_path / "file-history" / "file-history.sqlite") as db:
                db.execute("UPDATE saves SET status=? WHERE chat=?", (name, name))
        if name != "active":
            file_history.finish(owner)
        assert path.read_bytes() == b"cd"
    assert [r[0] for r in rows(tmp_path)] == ["active", "restore", "reverse"]
    assert file_history.usage(tmp_path) == 6
    assert file_history.deletion_blocker(tmp_path, "restore")
    assert file_history.deletion_blocker(tmp_path, "reverse")


def test_expiry_and_deletion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = 10.0
    monkeypatch.setattr(file_history, "now", lambda: now)
    for name in ("old", "delete", "keep"):
        owner = known_request(tmp_path, name, "1")
        target = tmp_path / name
        target.write_bytes(b"prior")
        save(owner, target, b"live")
        file_history.finish(owner)
        if name == "old":
            now += 31 * 86400
    file_history.delete(tmp_path, "delete", known_request(tmp_path, "delete", "1").generation)
    assert [r[0] for r in rows(tmp_path)] == ["keep"]
    assert (tmp_path / "delete").read_bytes() == b"live"
    with sqlite3.connect(tmp_path / "file-history" / "file-history.sqlite") as db:
        db.execute("UPDATE chunks SET original=?", (b"bad",))
    assert file_history.usage(tmp_path) == 0


def test_low_disk_does_not_block_edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(file_history, "free", lambda root: 1024**3)
    target = tmp_path / "note"
    target.write_bytes(b"old")
    with file_history.track() as coverage:
        save(known_request(tmp_path, "chat", "request"), target, b"new")
    assert target.read_bytes() == b"new"
    assert coverage.uncovered
    assert not (tmp_path / "file-history" / "file-history.sqlite").exists()


@pytest.mark.parametrize("replace", [False, True])
def test_reopen_without_completion_is_uncertain(tmp_path: Path, replace: bool) -> None:
    import subprocess
    import sys

    path = tmp_path / "note.txt"
    original = b"x" * (1024 * 1024 + 17)
    path.write_bytes(original)
    path.with_suffix(".stage").write_bytes(b"new")
    # End a separate interpreter between commit and completion without running finally.
    code = """
from pathlib import Path
import os, sys
from coscribe import file_history as history
path = Path(sys.argv[1])
draft = path.with_suffix(".stage")
from tests.test_file_history import known_request
with known_request(path.parent, "chat", "one").bind(), history.publication(path, draft):
    if sys.argv[2] == "True":
        draft.replace(path)
    os._exit(0)
"""
    subprocess.run([sys.executable, "-c", code, str(path), str(replace)], check=True)
    [record] = rows(tmp_path)
    assert record[5:] == (None, "prepared", original)
    assert file_history.usage(tmp_path) == len(original)
    assert path.read_bytes() == (b"new" if replace else original)
    save(known_request(tmp_path, "chat", "two"), path, b"second")
    assert rows(tmp_path)[1][6:] == ("conflict", b"new" if replace else original)


def test_missing_owner_and_unattributed_writers_are_outside_history(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    stage = tmp_path / "stage"
    state = tmp_path / "state"
    state.mkdir()
    with file_history.track("Write") as coverage, file_history.staged(path, stage):
        assert not coverage.saved
    with known_request(state, "chat", "one").bind():
        for name in ("RunPython", "MoveFile", "WritePresentation", "SaveTable"):
            with file_history.track(name) as coverage, file_history.staged(path, stage):
                assert not coverage.saved
    assert not file_history.exists(state)


@pytest.mark.parametrize("kind", ["gap", "noop", "failure"])
def test_clean_request_after_uncertainty(tmp_path: Path, kind: str) -> None:
    first = known_request(tmp_path, "a", "one")
    target = tmp_path / "note"
    target.write_bytes(b"original")
    save(first, target, b"one")
    if kind == "gap":
        target.write_bytes(b"external")
        save(first, target, b"two")
    elif kind == "noop":
        save(first, target, b"one")
    else:
        stage = tmp_path / "other"
        stage.write_bytes(b"pending")
        with first.bind(), pytest.raises(OSError), file_history.publication(target, stage):
            raise OSError("no swap")
    previous = rows(tmp_path)
    assert previous[-1][6] == ("conflict" if kind == "gap" else "not changed")
    earlier = target.read_bytes()
    save(known_request(tmp_path, "a", "two"), target, b"three")
    assert rows(tmp_path)[:-1] == previous
    assert rows(tmp_path)[-1][6:] == ("kept, not proven", earlier)


def test_journal_headroom_and_interrupted_finalization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = known_request(tmp_path, "a", "one")
    target = tmp_path / "note"
    target.write_bytes(b"first")
    assert (file_history.LIMIT, file_history._LIFETIME, file_history._RESERVE) == (
        5 * 1024**3,
        30 * 86400,
        1024**3,
    )
    with monkeypatch.context() as low:
        low.setattr(file_history, "free", lambda root: 1024**3 + 70000)
        with file_history.track() as c:
            save(owner, target, b"changed")
        assert not c.saved and c.uncovered and target.read_bytes() == b"changed"
    draft = tmp_path / "stage"
    draft.write_bytes(b"last")
    with monkeypatch.context() as low, owner.bind(), file_history.track() as c:
        with file_history.publication(target, draft):
            draft.replace(target)
            low.setattr(file_history, "free", lambda root: 1024**3)
        assert c.uncovered and not c.saved
    assert rows(tmp_path)[-1][5:] == (None, "prepared", b"changed")
    assert target.read_bytes() == b"last"


def test_next_turn_retires_abandoned_owner_but_keeps_live_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = 10.0
    monkeypatch.setattr(file_history, "now", lambda: clock)
    child = known_request(tmp_path, "a", "child")
    file_history.retain(child)
    try:
        for owner in (
            child,
            known_request(tmp_path, "a", "old"),
            known_request(tmp_path, "other", "parked"),
        ):
            target = tmp_path / owner.key
            target.write_bytes(b"prior")
            save(owner, target, b"result")
        clock += 31 * 86400
        file_history.start_request(known_request(tmp_path, "a", "next"))
        assert file_history.usage(tmp_path) == 10
        assert [r[1] for r in rows(tmp_path)] == ["child", "parked"]
    finally:
        file_history.release(child)


def test_database_page_limit_includes_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap = 128 * 1024
    monkeypatch.setattr(file_history, "_MAX_DATABASE", cap)
    target = tmp_path / "note"
    owner = known_request(tmp_path, "a", "one")
    target.write_bytes(b"first")
    save(owner, target, b"second")
    target.write_bytes(b"x" * cap)
    with file_history.track() as coverage:
        save(owner, target, b"last")
    assert coverage.uncovered and not coverage.saved
    assert target.read_bytes() == b"last"
    assert (tmp_path / "file-history" / "file-history.sqlite").stat().st_size <= cap
    [first] = rows(tmp_path)
    assert first[-1] == b"first"


def test_absent_after_interrupted_create_cannot_prove_continuity(tmp_path: Path) -> None:
    target, draft = tmp_path / "new", tmp_path / "stage"
    draft.write_bytes(b"one")
    first = known_request(tmp_path, "a", "first")
    file_history._prepare(first, target, draft)
    draft.write_bytes(b"two")
    with (
        known_request(tmp_path, "a", "next").bind(),
        file_history.track("Write") as c,
        file_history.publication(target, draft, exclusive=True),
    ):
        draft.rename(target)
    old, new = rows(tmp_path)
    assert old[5:] == (None, "prepared", None)
    assert new[6] == "conflict" and c.uncovered


def test_copy_verification_failure_does_not_prevent_save(tmp_path, monkeypatch):
    owner = known_request(tmp_path, "a", "one")
    target = tmp_path / "file"
    target.write_bytes(b"original")
    monkeypatch.setattr(file_history, "_stored_digest", lambda *_: "damaged")
    with file_history.track("Write") as result:
        save(owner, target, b"new")
    assert target.read_bytes() == b"new"
    assert result.uncovered and not result.saved and not result.rows


def test_history_readback_failure_cannot_refuse_an_ordinary_edit(tmp_path, monkeypatch):
    owner = known_request(tmp_path, "a", "one")
    target = tmp_path / "file"
    target.write_bytes(b"original")
    original = file_history._hash
    reads = 0

    def fail_later(path):
        nonlocal reads
        if path == target:
            reads += 1
            if reads > 1:
                raise OSError("history unavailable")
        return original(path)

    monkeypatch.setattr(file_history, "_hash", fail_later)
    with file_history.track("Write") as result:
        save(owner, target, b"new")
    assert target.read_bytes() == b"new"
    assert result.uncovered and not result.saved
    assert rows(tmp_path)[0][6:] == ("uncertain", b"original")


@pytest.mark.parametrize("phase", ["before_copy", "after_copy", "before_result"])
def test_interrupted_copy_transaction_or_result(tmp_path: Path, phase: str) -> None:
    import subprocess
    import sys

    path = tmp_path / "report.txt"
    path.write_bytes(b"old")
    path.with_suffix(".stage").write_bytes(b"new")
    script = """
import os, sys
from pathlib import Path
from coscribe import file_history as history
target = Path(sys.argv[1])
phase = sys.argv[2]
draft = target.with_suffix(".stage")
store = history._store
def interrupt(*args):
    if phase == "before_copy":
        os._exit(11)
    store(*args)
    if phase == "after_copy":
        os._exit(12)
history._store = interrupt
from tests.test_file_history import known_request
with known_request(target.parent, "a", "one").bind(), history.track("Write"):
    with history.publication(target, draft):
        draft.replace(target)
    os._exit(13)
"""
    child = subprocess.run([sys.executable, "-c", script, str(path), phase], check=False)
    assert child.returncode == {"before_copy": 11, "after_copy": 12, "before_result": 13}[phase]
    if phase == "before_result":
        assert path.read_bytes() == b"new"
        assert rows(tmp_path)[0][6:] == ("kept, not proven", b"old")
        with sqlite3.connect(tmp_path / "file-history" / "file-history.sqlite") as db:
            assert db.execute("SELECT tool_outcome FROM saves").fetchone() == ("unknown",)
    else:
        assert path.read_bytes() == b"old"
        assert file_history.usage(tmp_path) == 0
        assert rows(tmp_path) == []


def test_another_chat_cannot_continue_the_chain(tmp_path: Path) -> None:
    target = tmp_path / "note.txt"
    target.write_bytes(b"old")
    save(known_request(tmp_path, "one", "same"), target, b"first")
    save(known_request(tmp_path, "two", "same"), target, b"second")
    assert target.read_bytes() == b"second"
    assert rows(tmp_path)[1][6:] == ("conflict", b"first")


def test_damaged_first_copy_cannot_support_later_save(tmp_path: Path) -> None:
    owner = known_request(tmp_path, "a", "one")
    target = tmp_path / "note.txt"
    target.write_bytes(b"old")
    save(owner, target, b"one")
    with sqlite3.connect(tmp_path / "file-history" / "file-history.sqlite") as db:
        db.execute("UPDATE chunks SET original=?", (b"bad",))
    with file_history.track("Write") as result:
        save(owner, target, b"two")
    assert target.read_bytes() == b"two"
    assert result.uncovered and not result.saved
    assert rows(tmp_path)[1][6:] == ("conflict", b"one")


@pytest.mark.parametrize("paused", [True, False])
def test_restart_settlement_protects_waiting_turn_and_retires_idle_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, paused: bool
) -> None:
    state = tmp_path / "state"
    state.mkdir()
    owner = known_request(state, "chat", "one")
    target = tmp_path / "note"
    target.write_bytes(b"first")
    save(owner, target, b"next")
    draft = tmp_path / "draft"
    draft.write_bytes(b"last")
    file_history._prepare(owner, target, draft)
    draft.replace(target)
    [item] = file_history.interrupted(state)
    file_history.settle(state, *item, readable=True, paused=paused)
    assert not file_history.interrupted(state)
    assert rows(state)[0][-1] == b"first"
    assert rows(state)[1][6] == "kept, not proven"
    later = file_history.now() + file_history._LIFETIME + 1
    monkeypatch.setattr(file_history, "now", lambda: later)
    assert file_history.usage(state) == (5 if paused else 0)
    assert len(rows(state)) == (2 if paused else 0)
    assert target.read_bytes() == b"last"
