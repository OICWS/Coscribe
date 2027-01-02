"""Synthetic chat generations and disposal steps, without using the OS Recycle Bin."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessage

from coscribe import chat_cleanup, file_history
from coscribe.conversation import ChatFiles
from coscribe.runtime_lg.chat_store import ChatSaver
from coscribe.web import chat_deletion

from ..test_file_history import rows, save
from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _settings


@pytest.mark.parametrize("point", ["before", "admitted", "trash", "transaction", "committed"])
def test_checkpoint_boundary(tmp_path: Path, monkeypatch, point: str) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage("ok")])
    root = tmp_path / "state"
    processed = AsyncMock(return_value=["example.txt"])
    monkeypatch.setattr(ChatFiles, "trash", processed)
    target = tmp_path / "example.txt"
    target.write_bytes(b"earlier")

    def fail(*args, **kwargs):
        raise OSError("interrupted")

    original = chat_cleanup.Receipt.record

    def interrupted(self, db, chat, checkpoint):
        original(self, db, chat, checkpoint)
        fail()

    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/sample") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "example"})
            _receive_until(ws, "tasks_changed")
        owner = file_history.FileRequest(
            root, "sample", "one", chat_cleanup.generation(root, "sample")
        )
        save(owner, target, b"current")
        file_history.finish(owner)
        with monkeypatch.context() as fault:
            if point == "before":
                fault.setattr(file_history, "begin_delete", fail)
            elif point == "admitted":
                fault.setattr(chat_deletion, "_busy", fail)
            elif point == "trash":
                fault.setattr(ChatSaver, "_delete", fail)
            elif point == "transaction":
                fault.setattr(chat_cleanup.Receipt, "record", interrupted)
            else:
                fault.setattr(chat_deletion, "_complete", fail)
            response = client.delete("/api/threads/sample?files=trash")
            assert response.status_code in (409, 503)
            if point not in ("before", "admitted"):
                assert response.json()["trashed"] == ["example.txt"]
            assert bool(chat_cleanup.pending(root)) == (point == "committed")
        target.write_bytes(b"new ordinary file")
    for _ in range(2):
        with _client_lg(tmp_path, monkeypatch, model) as client:
            assert bool(client.get("/api/threads").json()) == (point != "committed")
            assert not chat_cleanup.pending(root)
            assert bool(rows(root)) == (point != "committed")
            assert target.read_bytes() == b"new ordinary file"
    assert processed.await_count == int(point not in ("before", "admitted"))


@pytest.mark.parametrize("work", ["active", "agent", "scheduled", "background"])
async def test_busy_has_no_file_side_effects(tmp_path, monkeypatch, work):
    settings = _settings(tmp_path)
    root = settings.state_dir
    chat = "ordinary"
    prepare = AsyncMock()
    session = SimpleNamespace(
        stop_and_wait=AsyncMock(),
        turn_running=work == "active",
        _turn_lock=SimpleNamespace(locked=lambda: False, closing=False),
    )
    if work == "scheduled":
        chat = chat_deletion.SCHEDULED_THREAD_PREFIX + "example"
        run = SimpleNamespace(thread_id=chat, status="running")
        monkeypatch.setattr(
            chat_deletion.ScheduledTriggerStore,
            "list_all",
            lambda self: [SimpleNamespace(runs=[run])],
        )
    if work in ("agent", "background"):
        folder = root / ("subagent_tasks" if work == "agent" else "background_tasks")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "one.json").write_text(
            '{"thread_id":"ordinary","status":"running"}', encoding="utf-8"
        )
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    with pytest.raises(HTTPException) as refusal:
        await chat_deletion.delete_chat(settings, None, {chat: session}, chat, prepare)
    assert refusal.value.status_code == 409 and not session._turn_lock.closing
    assert before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    prepare.assert_not_called()


def test_private_marker_absent_from_web_and_fork(tmp_path, monkeypatch):
    from ..test_history_storage import inventory_fixture

    folder = inventory_fixture(tmp_path)
    path = "state/file-history/example-history-marker.pdf"
    model = FakeToolCallingChatModel(responses=[AIMessage("ok")])
    with _client_lg(tmp_path, monkeypatch, model, workspace_root=tmp_path) as client:
        with client.websocket_connect("/ws/marker") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "example"})
            _receive_until(ws, "tasks_changed")
        prefix = "/api/threads/marker/workspace/0/"
        for response in (
            client.get(prefix + "list?path=state"),
            client.get(prefix + "search?q=example"),
            client.get(prefix + "raw/" + path),
            client.get("/api/threads/marker/files/download", params={"path": path}),
            client.get("/api/attachment/pdf", params={"thread_id": "marker", "path": path}),
            client.get("/api/threads/marker/open-file", params={"path": path}),
        ):
            assert (
                b"archived-77182" not in response.content
                and b"example-history-marker" not in response.content
            )
            assert response.status_code in (200, 400, 404)
        fork = client.post("/api/threads/marker/fork", json={"title": "Example"}).json()[
            "thread_id"
        ]
        with client.websocket_connect("/ws/" + fork) as ws:
            history = _receive_until(ws, "history")
            assert "archived-77182" not in str(history) and "example-history-marker" not in str(
                history
            )
        assert list(tmp_path.rglob("example-history-marker.pdf")) == [
            folder / "example-history-marker.pdf"
        ]


@pytest.mark.parametrize("case", ["reused", "missing", "damaged", "changed", "workspace"])
def test_only_verified_generation_is_cleaned(tmp_path, case):
    import json
    import sqlite3
    from contextlib import closing

    from coscribe.conversation import ArtifactRegistry
    from coscribe.runtime_lg.chat_store import SCHEMA

    settings = _settings(tmp_path)
    root = settings.state_dir
    database = chat_cleanup.database(root)
    database.parent.mkdir(parents=True, exist_ok=True)
    old = "ordinary-" + "a" * 32 + ".jsonl"
    new = "ordinary-" + "b" * 32 + ".jsonl"
    registry = ArtifactRegistry(root)
    entry = {
        "id": "one",
        "thread_id": "ordinary",
        "owner": {"generation": old, "workspace": "gone"},
        "location": "synthetic",
    }
    expected = json.dumps({"one": registry._digest(entry)})
    if case == "changed":
        entry["location"] = "different"
    registry._save([entry])
    with closing(sqlite3.connect(database)) as db, db:
        db.executescript(
            SCHEMA
            + chat_cleanup.SCHEMA
            + "CREATE TABLE checkpoints(thread_id,checkpoint_id,checkpoint_ns);"
        )
        db.execute("INSERT INTO files(thread,name) VALUES('ordinary',?)", (old,))
        db.execute("INSERT INTO checkpoints VALUES('ordinary','first','')")
    target = tmp_path / "note"
    target.write_bytes(b"old")
    owner = file_history.FileRequest(root, "ordinary", "one", old)
    save(owner, target, b"updated")
    file_history.finish(owner)
    with closing(sqlite3.connect(database)) as db, db:
        chat_cleanup.Receipt("ordinary", old, "gone", expected).record(db, "ordinary", "first")
        db.execute("DELETE FROM files")
        db.execute("DELETE FROM checkpoints")
        if case == "reused":
            db.execute("INSERT INTO files(thread,name) VALUES('ordinary',?)", (new,))
            db.execute("INSERT INTO checkpoints VALUES('ordinary','next','')")
    if case == "reused":
        save(file_history.FileRequest(root, "ordinary", "one", new), target, b"current")
    if case == "missing":
        database.unlink()
    if case == "damaged":
        database.write_bytes(b"not a database")
    sidecar = chat_deletion.ThreadFiles(settings).title_sidecar_path("ordinary")
    sidecar.write_text("current title", encoding="utf-8")
    for _ in range(2):
        if case == "damaged":
            with pytest.raises(sqlite3.DatabaseError):
                chat_deletion.recover(settings)
        else:
            chat_deletion.recover(settings)
        assert registry.entries() == [entry]
        assert sidecar.read_text(encoding="utf-8") == "current title"
        assert [r[-1] for r in rows(root)] == ([b"updated"] if case == "reused" else [b"old"])
    if case in ("changed", "workspace"):
        assert chat_cleanup.pending(root)
        assert file_history.clear_idle(root)["files"] == 1


async def test_admitted_removal_holds_work_until_release(tmp_path):
    from coscribe.conversation.turn_lock import TurnLock

    root = tmp_path / "state"
    owner = file_history.FileRequest(root, "example", "one")
    lock = TurnLock(lambda active: None)
    lock.closing = True
    file_history.begin_delete(root, "example")
    try:
        with pytest.raises(ValueError, match="closing"):
            await lock.acquire()
        ready = AsyncMock(return_value=True)
        assert not await lock.try_acquire_if(ready)
        ready.assert_not_called()
        with pytest.raises(ValueError, match="deletion"):
            file_history.retain(owner)
        with pytest.raises(ValueError, match="deletion"), file_history.operation(owner):
            pytest.fail("An admitted deletion must exclude a fork")
    finally:
        file_history.end_delete(root, "example", False)
    with file_history.operation(owner), pytest.raises(OSError):
        file_history.begin_delete(root, "example")


def test_clear_idle_from_storage(tmp_path, monkeypatch):
    model = FakeToolCallingChatModel(responses=[AIMessage("ok")])
    root = tmp_path / "state"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/sample") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "example"})
            _receive_until(ws, "tasks_changed")
        owner = file_history.FileRequest(
            root, "sample", "one", chat_cleanup.generation(root, "sample")
        )
        target = tmp_path / "example.txt"
        target.write_bytes(b"synthetic-original" * 10000)
        save(owner, target, b"current")
        path = "/api/storage/file_history/clear"
        assert client.post(path).json()["left"] == 1
        file_history.finish(owner)
        result = client.post(path).json()
        assert result["freed"] > 0 and result["files"] == 1 and result["left"] == 0
        assert target.read_bytes() == b"current"


@pytest.mark.parametrize(
    "phase",
    ["before", "admitted", "trash", "transaction", "commit", "1", "2", "3", "4", "finished"],
)
def test_cleanup_process_stop(tmp_path, monkeypatch, phase):
    """Exit the disposable child without running cleanup handlers."""
    import subprocess
    import sys

    model = FakeToolCallingChatModel(responses=[AIMessage("ok")])
    root = tmp_path / "state"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/sample") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "example"})
            _receive_until(ws, "tasks_changed")
    target = tmp_path / "example.txt"
    target.write_bytes(b"original-marker")
    owner = file_history.FileRequest(root, "sample", "one", chat_cleanup.generation(root, "sample"))
    save(owner, target, b"updated")
    file_history.finish(owner)
    script = """
import asyncio, os, sys
from pathlib import Path
from coscribe import chat_cleanup, file_history
from coscribe.config import Settings
from coscribe.runtime_lg.chat_store import open_chat_store
from coscribe.web import chat_deletion

base=Path(sys.argv[1])
phase=sys.argv[2]
root=base/"state"
settings=Settings(_env_file=None,state_dir=root,workspace_root=base/"workspace",default_model="fake:model")
def stop(*args,**kwargs):
    os._exit(19)
async def trash():
    (base/"processed").write_bytes(b"once")
    if phase=="trash":
        stop()
record=chat_cleanup.Receipt.record
advance=chat_cleanup.Receipt.advance
def transaction(self,db,chat,checkpoint):
    record(self,db,chat,checkpoint)
    stop()
def checkpoint(self,db,step,*,done=False):
    if phase==str(step):
        stop()
    advance(self,db,step,done=done)
    if done and phase=="finished":
        stop()
async def run():
    async with open_chat_store(root) as saver:
        if phase=="before":
            file_history.begin_delete=stop
        elif phase=="admitted":
            chat_deletion._busy=stop
        elif phase=="transaction":
            chat_cleanup.Receipt.record=transaction
        elif phase=="commit":
            chat_deletion._complete=stop
        chat_cleanup.Receipt.advance=checkpoint
        await chat_deletion.delete_chat(settings,saver,{},"sample",trash)
asyncio.run(run())
"""
    child = subprocess.run([sys.executable, "-c", script, str(tmp_path), phase], check=False)
    assert child.returncode == 19
    committed = phase not in ("before", "admitted", "trash", "transaction")
    assert (tmp_path / "processed").exists() == (phase not in ("before", "admitted"))
    assert bool(chat_cleanup.pending(root)) == (committed and phase != "finished")
    target.write_bytes(b"new at same location")
    trash = AsyncMock(side_effect=AssertionError("never repeat user file actions"))
    monkeypatch.setattr(ChatFiles, "trash", trash)
    for _ in range(2):
        with _client_lg(tmp_path, monkeypatch, model) as client:
            assert bool(client.get("/api/threads").json()) != committed
            assert bool(rows(root)) != committed
            assert not chat_cleanup.pending(root)
            assert target.read_bytes() == b"new at same location"
            if committed:
                assert all(
                    b"original-marker" not in p.read_bytes()
                    for p in (root / "file-history").iterdir()
                )
    trash.assert_not_called()
