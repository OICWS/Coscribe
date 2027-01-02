"""Disposable data only. Exercise the verified-copy count and ordinary public listings."""

import sqlite3
from pathlib import Path

import pytest

from coscribe import file_history
from coscribe.conversation.folder_brief import folder_listing
from coscribe.tools.files import FileToolkit
from coscribe.web.routes.workspace import find_files, list_folder

from .test_file_history import known_request, save


@pytest.mark.parametrize("action", ["expiry", "clear", "delete"])
def test_purging_idle_history_returns_space(tmp_path: Path, monkeypatch, action: str) -> None:
    state = tmp_path / "state"
    state.mkdir()
    owner = known_request(state, "example", "one")
    target = tmp_path / "note.txt"
    marker = b"synthetic-archived-content-77182"
    target.write_bytes(marker * 33000)
    save(owner, target, b"current")
    file_history.finish(owner)
    directory = state / "file-history"
    database = directory / "file-history.sqlite"
    before = database.stat().st_size
    assert marker in database.read_bytes()
    with sqlite3.connect(database) as reader:
        assert reader.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        if action == "expiry":
            later = file_history.now() + file_history._LIFETIME + 1
            monkeypatch.setattr(file_history, "now", lambda: later)
            assert file_history.usage(state) == 0
        elif action == "clear":
            assert file_history.clear_idle(state)["freed"] > 0
        else:
            file_history.delete(state, owner.chat, owner.generation)
        assert database.stat().st_size < before
        assert all(marker not in p.read_bytes() for p in directory.iterdir())
    reader.close()
    assert target.read_bytes() == b"current"


def test_ordinary_listings_only_show_work_files(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    target = state / "example.txt"
    target.write_text("earlier", encoding="utf-8")
    save(known_request(state, "chat", "key"), target, b"current")
    tools = FileToolkit(tmp_path)
    for listing in (
        tools.list_files(folders=True),
        list_folder(state),
        find_files(tmp_path, "e"),
        folder_listing(state),
    ):
        assert "example.txt" in str(listing)
        assert "file-history" not in str(listing)
    assert target.read_bytes() == b"current"


def check_inventory(root: Path, folder: Path) -> None:
    from datetime import UTC, datetime

    from coscribe.tools import WorkspaceScope
    from coscribe.tools._office_search import GrepRequest
    from coscribe.web.problem_report import problem_report
    from coscribe.web.routes.files import _attachment_pdf
    from coscribe.web.routes.workspace import _inside

    synthetic = folder / "example-history-marker.pdf"
    scope = WorkspaceScope(root)
    tools = FileToolkit(root)
    for action in (scope.resolve, scope.viewer_source, tools.read_file, tools.get_file_info):
        with pytest.raises(PermissionError) as result:
            action(str(synthetic))
        assert synthetic.name not in str(result.value)
    for action in (
        lambda: scope.resolve(str(synthetic), write=True),
        lambda: scope.resolve(str(folder.parent), delete=True),
        lambda: scope.check_readable(folder.parent),
        lambda: tools.copy_file(str(synthetic), "other.txt"),
    ):
        with pytest.raises((PermissionError, ValueError)):
            action()
    assert not (root / "other.txt").exists()
    assert _inside(root, str(synthetic.relative_to(root))) is None
    attachment = _attachment_pdf(scope, str(synthetic))
    assert not isinstance(attachment, tuple)
    for output in (
        tools.list_files(folders=True),
        tools.search_files(GrepRequest("history-marker")),
        list_folder(root),
        find_files(root, "example"),
        folder_listing(root),
        attachment.body,
        problem_report(
            state_dir=root / "state",
            checked=datetime.now(UTC),
            checks=[],
            crash=None,
            words="ordinary",
        ),
    ):
        assert synthetic.name not in str(output) and "archived-77182" not in str(output)
    sibling = root / "state" / "script-output" / "ordinary.txt"
    sibling.parent.mkdir(exist_ok=True)
    if sibling.exists():
        assert "public example" in tools.read_file(str(sibling))
    tools.write_file(str(sibling), "public example")
    assert "public example" in tools.read_file(str(sibling))


def inventory_fixture(root: Path) -> Path:
    from coscribe import private_history

    folder = private_history.register(root / "state")
    folder.mkdir(parents=True)
    (folder / "example-history-marker.pdf").write_bytes(b"archived-77182")
    return folder


def test_synthetic_inventory(tmp_path: Path) -> None:
    import os

    folder = inventory_fixture(tmp_path)
    check_inventory(tmp_path, folder)
    if os.name != "nt":
        alias = tmp_path / "other-view"
        alias.symlink_to(folder, target_is_directory=True)
        check_inventory(tmp_path, alias)
    assert (folder / "example-history-marker.pdf").read_bytes() == b"archived-77182"
