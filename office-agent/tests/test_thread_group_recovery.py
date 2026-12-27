"""An interrupted group change can be recovered by a fresh sidebar, without a user retry."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from coscribe.conversation.thread_meta import ThreadMetaStore
from coscribe.state_files import StateUnreadable
from coscribe.tools import document_files


def populate(root: Path) -> ThreadMetaStore:
    store = ThreadMetaStore(root)
    store.add_group("Incoming")
    store.add_group("Other")
    for t in ("alpha", "beta", "gamma"):
        store.update(t, group="Other" if t == "gamma" else "Incoming", kept=True)
    store.update("alpha", closed_outputs={"private-output-path": "ack"})
    return store


def change(store: ThreadMetaStore, delete: bool) -> None:
    if delete:
        store.delete_group("Incoming")
    else:
        store.rename_group("Incoming", "Finished")


@pytest.mark.parametrize("delete", [False, True])
def test_persistent_failure_recovers_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, delete: bool
) -> None:
    store = populate(tmp_path)
    original = {p: p.read_bytes() for p in tmp_path.iterdir()}
    ordinary_write = document_files.write_state_json
    done: list[Path] = []

    def disk_full(path: Path, data: object, **kw: Any) -> None:
        if done:
            raise OSError("state volume no longer accepts writes")
        ordinary_write(path, data, **kw)
        done.append(path)

    with monkeypatch.context() as fault:
        fault.setattr(document_files, "write_state_json", disk_full)
        with pytest.raises(OSError):
            change(store, delete)
        assert len(done) == 1 and done[0].read_bytes() != original[done[0]]
        with pytest.raises(StateUnreadable):
            ThreadMetaStore(tmp_path).groups()
        with pytest.raises(StateUnreadable):
            ThreadMetaStore(tmp_path).add_group("Cannot start another change")
    journal = tmp_path / ".thread-group-change.json"
    assert journal.is_file() and "private-output-path" not in journal.read_text(encoding="utf-8")
    if os.name != "nt":
        assert journal.stat().st_mode & 0o077 == 0
    assert ThreadMetaStore(tmp_path).groups() == ["Incoming", "Other"]
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == original
    change(ThreadMetaStore(tmp_path), delete)
    assert store.groups() == (["Other"] if delete else ["Finished", "Other"])


@pytest.mark.parametrize("delete", [False, True])
def test_no_intent_no_member_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, delete: bool
) -> None:
    store = populate(tmp_path)
    original = {p: p.read_bytes() for p in tmp_path.iterdir()}
    from coscribe.conversation import _group_recovery

    def refuse(*a: Any, **kw: Any) -> None:
        raise PermissionError("cannot keep an intent")

    monkeypatch.setattr(_group_recovery, "write_state", refuse)
    with pytest.raises(OSError):
        change(store, delete)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == original


def test_recovery_changes_only_the_group_and_remembers_a_committed_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = populate(tmp_path)
    ordinary = document_files.write_state_json
    done: list[Path] = []

    def stop(path: Path, data: object, **kw: Any) -> None:
        if done:
            raise OSError("volume unavailable")
        ordinary(path, data, **kw)
        done.append(path)

    with monkeypatch.context() as fault:
        fault.setattr(document_files, "write_state_json", stop)
        with pytest.raises(OSError):
            change(store, False)
    meta = json.loads(done[0].read_bytes())
    meta["unseen"] = True
    ordinary(done[0], meta, root=tmp_path)
    assert ThreadMetaStore(tmp_path).groups() == ["Incoming", "Other"]
    assert json.loads(done[0].read_bytes()) == {**meta, "group": "Incoming"}

    # The index was published but the process stopped before clearing the intent.
    unlink = Path.unlink

    def no_cleanup(path: Path, *a: Any, **kw: Any) -> None:
        if path.name == ".thread-group-change.json":
            raise PermissionError("scanner")
        unlink(path, *a, **kw)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", no_cleanup)
        change(store, False)
        reopened = ThreadMetaStore(tmp_path)
        assert reopened.groups() == ["Finished", "Other"]
        assert reopened.get("alpha")["group"] == "Finished"
        with pytest.raises(StateUnreadable):
            reopened.add_group("Do not overwrite the old intent")
        assert (tmp_path / ".thread-group-change.json").is_file()
    reopened = ThreadMetaStore(tmp_path)
    assert reopened.groups() == ["Finished", "Other"]
    assert reopened.get("alpha")["group"] == reopened.get("beta")["group"] == "Finished"
    assert not (tmp_path / ".thread-group-change.json").exists()
