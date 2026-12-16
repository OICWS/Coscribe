"""At the point of replacement each private store still has its previous record."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from coscribe.conversation import ThreadMetaStore, keep_for_undo, steps_left, undo_board_edit
from coscribe.conversation.board_edits import (
    board_edits_since_told,
    note_board_undo,
    remember_board_edit,
)
from coscribe.conversation.thread_meta import ThreadModelStore
from coscribe.tools import DesignSystemStore, _file_locks

from .test_board_edits import _page
from .test_design_systems import _png


@contextmanager
def _interrupt() -> Iterator[None]:
    staged = []

    def fail(tmp: Path, path: Path) -> None:
        assert tmp.parent == path.parent and tmp != path
        assert tmp.read_bytes()
        staged.append(tmp)
        raise PermissionError("interrupted replace")

    with patch.object(_file_locks, "replace_with_retry", fail):
        yield
    assert len(staged) == 1 and not staged[0].exists()


@pytest.mark.parametrize("undo", [False, True])
def test_inspector_notes(tmp_path: Path, undo: bool) -> None:
    page = _page(tmp_path)
    remember_board_edit(page, "first", tmp_path)
    remember_board_edit(page, "second", tmp_path)
    with _interrupt(), pytest.raises(PermissionError, match="interrupted replace"):
        if undo:
            note_board_undo(page, "second", tmp_path)
        else:
            remember_board_edit(page, "third", tmp_path)
    edits = board_edits_since_told(tmp_path / "ui.design.json", tmp_path)
    assert [row["edit"] for row in edits] == ["first", "second"]


def test_undo_record(tmp_path: Path) -> None:
    page = _page(tmp_path)
    keep_for_undo(page, "previous", "first", tmp_path)
    with _interrupt(), pytest.raises(PermissionError, match="interrupted replace"):
        keep_for_undo(page, page.read_text(encoding="utf-8"), "second", tmp_path)
    assert steps_left(page, tmp_path) == {"undo": 1, "redo": 0}
    undo_board_edit(page, tmp_path)
    assert page.read_text(encoding="utf-8") == "previous"


def test_conversation_metadata(tmp_path: Path) -> None:
    meta = ThreadMetaStore(tmp_path)
    saved = meta.update("chat", archived=True)
    meta.add_group("Work")
    ThreadModelStore(tmp_path).set("chat", "provider:old", "low")
    with _interrupt(), pytest.raises(PermissionError, match="interrupted replace"):
        meta.update("chat", unseen=True)
    with _interrupt(), pytest.raises(PermissionError, match="interrupted replace"):
        meta.add_group("Private")
    with _interrupt():  # The switch succeeds even when its restart preference cannot be saved.
        ThreadModelStore(tmp_path).set("chat", "provider:new", "high")
    assert ThreadMetaStore(tmp_path).get("chat") == saved
    assert ThreadMetaStore(tmp_path).groups() == ["Work"]
    assert ThreadModelStore(tmp_path).get("chat") == ("provider:old", "low")


def test_design_library(tmp_path: Path) -> None:
    store = DesignSystemStore(tmp_path)
    key = store.create("Original")["id"]
    old = store.get(key)
    other = store.create("Another")["id"]
    store.choose_for_thread("chat", key)
    with _interrupt(), pytest.raises(PermissionError, match="interrupted replace"):
        store.update(key, {**old, "name": "Changed"})
    with _interrupt(), pytest.raises(PermissionError, match="interrupted replace"):
        store.choose_for_thread("chat", other)
    with _interrupt(), pytest.raises(PermissionError, match="interrupted replace"):
        store.add_asset(key, _png(4, 4), "logo")
    assert DesignSystemStore(tmp_path).get(key) == old
    assert DesignSystemStore(tmp_path).chosen_for_thread("chat") == old
    assert not list(store.root.rglob("*.png"))


def test_private_writes_reject_traversal_before_creating_anything(tmp_path: Path) -> None:
    from coscribe.tools.document_files import write_state_json

    root = tmp_path / "state"
    old = tmp_path / "original.json"
    old.write_bytes(b"old")
    store = DesignSystemStore(root)
    for path in (root / ".." / old.name, tmp_path / "new" / "record.json"):
        with pytest.raises(ValueError):
            write_state_json(path, {}, root=root)
    assert store.add_asset("../original", _png(4, 4), "logo") is None
    assert store.duplicate("../original", "copy") is None
    assert list(tmp_path.iterdir()) == [old]
    assert old.read_bytes() == b"old"


def test_redirected_asset_folder_is_rejected_before_any_write(tmp_path: Path) -> None:
    store = DesignSystemStore(tmp_path / "state")
    key = store.create("Original")["id"]
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "old").write_bytes(b"original")
    try:
        (store.root / key / "assets").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks unavailable")

    def snapshot() -> dict[Path, bytes | None]:
        return {p: p.read_bytes() if p.is_file() else None for p in tmp_path.rglob("*")}

    before = snapshot()
    with pytest.raises(ValueError):
        store.add_asset(key, _png(4, 4), "logo")
    with pytest.raises(ValueError):
        store.duplicate(key, "copy")
    assert snapshot() == before
