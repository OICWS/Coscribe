"""Synthetic checkpoint lifetimes and cleanup receipts. No external actions."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from coscribe import chat_cleanup, file_history
from coscribe.conversation import ArtifactRegistry, ChatFiles, chat_files
from coscribe.web import chat_deletion
from coscribe.web.artifact_adoption import ArtifactAdoption

from ..test_file_history import known_request, rows, save
from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _settings


def replace_generation(root: Path) -> None:
    with sqlite3.connect(chat_cleanup.database(root)) as db:
        db.execute(
            "UPDATE files SET name=? WHERE thread='sample'", ("sample-" + "b" * 32 + ".jsonl",)
        )
        db.execute("UPDATE checkpoints SET checkpoint_id='two' WHERE thread_id='sample'")


def test_late_child_after_restart(tmp_path):
    old = known_request(tmp_path, "sample", "same")
    replace_generation(tmp_path)
    assert file_history.resume_generation(tmp_path, "sample", "one") is None
    assert file_history.resume_generation(tmp_path, "sample", "two") != old.generation
    child = """
import sys
from pathlib import Path
from coscribe import file_history
from tests.test_file_history import save
root = Path(sys.argv[1])
for generation in (sys.argv[2], None):
    request = file_history.FileRequest(root, "sample", "same", generation)
    with file_history.track("Write") as coverage:
        save(request,root/"note", b"ordinary")
    assert not coverage.rows and "note" in coverage.omissions[0]
    assert not file_history.exists(root)
"""
    subprocess.run([sys.executable, "-c", child, str(tmp_path), old.generation], check=True)
    assert (tmp_path / "note").read_bytes() == b"ordinary"


def test_missing_durable_origin_keeps_ordinary_edit(tmp_path):
    owner = known_request(tmp_path, "sample", "same")
    with sqlite3.connect(chat_cleanup.database(tmp_path)) as db:
        db.execute("DELETE FROM files WHERE thread='sample'")
    path = tmp_path / "note"
    path.write_bytes(b"before")
    with file_history.track("Write") as coverage:
        save(owner, path, b"after")
    assert path.read_bytes() == b"after"
    assert coverage.uncovered and "note" in coverage.omissions[0]
    assert not coverage.rows and not file_history.exists(tmp_path)


def test_generation_changed_during_copy(tmp_path, monkeypatch):
    owner = known_request(tmp_path, "sample", "same")
    target = tmp_path / "note"
    target.write_bytes(b"earlier")
    with file_history._write(tmp_path) as db:
        assert not db.execute("SELECT 1 FROM saves").fetchone()
    store = file_history._store

    def changed(*args):
        store(*args)
        replace_generation(tmp_path)

    monkeypatch.setattr(file_history, "_store", changed)
    with file_history.track("Write") as coverage:
        save(owner, target, b"ordinary")
    assert coverage.omissions and not coverage.rows and not rows(tmp_path)
    assert target.read_bytes() == b"ordinary"


@pytest.mark.parametrize("cleanup", ["expiry", "clear"])
def test_restart_separates_equal_keys(tmp_path, monkeypatch, cleanup):
    old = known_request(tmp_path, "sample", "same")
    path = tmp_path / "old"
    path.write_bytes(b"prior")
    draft = tmp_path / "draft"
    draft.write_bytes(b"next")
    file_history._prepare(old, path, draft)
    [item] = file_history.interrupted(tmp_path)
    replace_generation(tmp_path)
    new = known_request(tmp_path, "sample", "same")
    new_path = tmp_path / "modern"
    new_path.write_bytes(b"modern")
    save(new, new_path, b"new")
    assert not file_history.belongs(tmp_path, item[0], "sample")
    file_history.start_request(
        file_history.FileRequest(tmp_path, "sample", "later", old.generation)
    )
    file_history.settle(tmp_path, *item, readable=False, paused=True)
    file_history.finish(old)
    assert not file_history.deletion_blocker(tmp_path, "sample")
    if cleanup == "expiry":
        later = file_history.now() + file_history._LIFETIME + 1
        monkeypatch.setattr(file_history, "now", lambda: later)
        assert file_history.usage(tmp_path) == 6
    else:
        assert file_history.clear_idle(tmp_path)["files"] == 1
    assert [row[-1] for row in rows(tmp_path)] == [b"modern"]
    file_history.start_request(known_request(tmp_path, "sample", "next"))
    file_history.clear_idle(tmp_path)
    assert not rows(tmp_path)


@pytest.mark.parametrize("cleanup", ["expiry", "clear"])
def test_mixed_registrations_resume_independently(tmp_path, monkeypatch, cleanup):
    settings = _settings(tmp_path)
    root = settings.state_dir
    owner = known_request(root, "sample", "one")
    path = tmp_path / "note"
    path.write_bytes(b"before")
    save(owner, path, b"after")
    file_history.finish(owner)
    registry = ArtifactRegistry(root)
    entries = [
        dict(
            id=k,
            thread_id="sample",
            location=k,
            owner={"generation": owner.generation, "workspace": "demo"},
        )
        for k in ("pending", "unavailable", "valid")
    ]
    expected = json.dumps({"incomplete": None, **{e["id"]: registry._digest(e) for e in entries}})
    entries[0]["location"] = "changed"
    other = dict(entries[0], id="other", thread_id="other")
    registry._save([*entries, other])
    with sqlite3.connect(chat_cleanup.database(root)) as db:
        db.executescript(chat_cleanup.SCHEMA)
        chat_cleanup.Receipt("sample", owner.generation, "demo", expected).record(
            db, "sample", "one"
        )
        db.execute("DELETE FROM files")
        db.execute("DELETE FROM checkpoints")

    def current(_, row):
        if row["id"] == "unavailable":
            raise OSError("ordinary record unavailable")
        assert row["id"] == "valid"
        return object(), {}

    monkeypatch.setattr(ArtifactRegistry, "current", staticmethod(current))
    for _ in range(2):
        chat_deletion.recover(settings)
        assert ArtifactRegistry(root).entries() == [
            entries[0],
            entries[1],
            dict(entries[2], owner={"retained": "demo"}),
            other,
        ]
        assert len(chat_cleanup.pending(root)) == 1
    if cleanup == "expiry":
        later = file_history.now() + file_history._LIFETIME + 1
        monkeypatch.setattr(file_history, "now", lambda: later)
        assert file_history.usage(root) == 0
    else:
        assert file_history.clear_idle(root)["files"] == 1
    assert not rows(root)


def test_recycle_reports_processed_before_registration_error(tmp_path, monkeypatch):
    model = FakeToolCallingChatModel(responses=[AIMessage("ok")])
    adopt = AsyncMock()
    monkeypatch.setattr(ArtifactAdoption, "adopt", adopt)
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/sample") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
        adopt.reset_mock()
        workspace = tmp_path / "workspace"
        listed = [{"absolute_path": str(workspace / name)} for name in ("first.txt", "second.txt")]
        for row in listed:
            Path(row["absolute_path"]).write_bytes(b"sample")
        revision = ChatFiles.revision(listed)
        entries = [dict(location=r["absolute_path"], id=str(i)) for i, r in enumerate(listed)]
        record = Mock()
        record.unchanged.return_value = entries
        monkeypatch.setattr(ChatFiles, "of", AsyncMock(side_effect=lambda *_: list(listed)))
        monkeypatch.setattr(ChatFiles, "record", staticmethod(lambda *_: record))
        monkeypatch.setattr(ArtifactRegistry, "entries", lambda *_: entries)
        remove = Mock(side_effect=OSError("registration unavailable"))
        monkeypatch.setattr(ArtifactRegistry, "remove", remove)
        moved = []
        attempts = []

        def move(path):
            attempts.append(path)
            if moved:
                raise OSError("left in place")
            moved.append(path)
            listed.pop(0)

        monkeypatch.setattr(chat_files, "_trash_one", move)
        url = "/api/threads/sample?files=trash&revision="
        assert client.delete(url + "stale").status_code == 409
        adopt.assert_not_called()
        assert not moved
        response = client.delete(url + revision)
        assert response.status_code == 503
        assert response.json()["trashed"] == moved == [str(workspace / "first.txt")]
        remove.assert_called_once()
        adopt.assert_not_called()
    for _ in range(2):
        with _client_lg(tmp_path, monkeypatch, model) as client:
            assert client.delete(url + revision).status_code == 409
            assert not chat_cleanup.pending(tmp_path / "state")
            assert moved == [str(workspace / "first.txt")]
            assert attempts == [str(workspace / name) for name in ("first.txt", "second.txt")]
