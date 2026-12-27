"""Both rename entry points keep the registry binding with the file it names."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from coscribe.conversation import ArtifactRegistry, rename_file
from coscribe.conversation.file_moves import FileMoves, Followed
from coscribe.runtime import DEFAULT_ENVIRONMENT
from coscribe.tools import WorkspaceScope

from .web.helpers import FakeToolCallingChatModel, _client_lg, _run_turn, _tool_call


def _registered(root: Path) -> tuple[ArtifactRegistry, Path, str]:
    source = root / "workspace" / "plan.md"
    source.parent.mkdir()
    source.write_bytes(b"---\ncoscribe: doc\n---\n\nOriginal")
    registry = ArtifactRegistry(root / "state")
    registry.adopt(
        [str(source)], [str(source.parent)], "first", owner={"retained": DEFAULT_ENVIRONMENT}
    )
    return registry, source, registry.entries()[0]["id"]


@pytest.mark.parametrize("menu", [True, False], ids=["artifact-rename", "MoveFile"])
def test_move_preserves_the_registered_identity_when_the_path_is_reused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, menu: bool
) -> None:
    registry, source, identity = _registered(tmp_path)
    target = source.with_name("archive.md")
    move = _tool_call("move", "MoveFile", {"source": source.name, "destination": target.name})
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[move]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        if menu:
            response = client.post(f"/api/artifacts/{identity}/rename", json={"name": "archive"})
            assert response.status_code == 200 and response.json()["id"] == identity
        else:
            _run_turn(client, "first", "archive the plan")
    assert not source.exists() and target.read_bytes().endswith(b"Original")
    source.write_bytes(b"---\ncoscribe: doc\n---\n\nReplacement")
    registry.adopt([str(source)], [str(source.parent)], "second")
    rows = {r["location"]: r["id"] for r in registry.entries()}
    assert rows[str(target)] == identity != rows[str(source)]


def test_a_failed_record_of_the_rename_rolls_it_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, source, _ = _registered(tmp_path)
    before = registry.entries()

    def locked(*_: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(FileMoves, "replace", locked)
    with pytest.raises(OSError):
        rename_file(source, "archive", registry.mover())
    assert registry.entries() == before and source.read_bytes().endswith(b"Original")
    assert not source.with_name("archive.md").exists()


def test_a_deleted_artifacts_rename_stays_on_record_when_its_first_path_is_reused(
    tmp_path: Path,
) -> None:
    registry, source, identity = _registered(tmp_path)
    rename_file(source, "archive", registry.mover())
    registry.remove(identity)
    source.write_bytes(b"---\ncoscribe: doc\n---\n\nAnother")
    registry.adopt([str(source)], [str(source.parent)], "second")
    assert registry.entries()[0]["id"] != identity
    assert [row["from"] for row in registry.moves.rows()] == [str(source)]


def test_a_path_follows_each_rename_made_after_the_call(tmp_path: Path) -> None:
    def row(source: str, target: str, minute: int) -> dict[str, str]:
        at = f"2026-12-22T10:0{minute}:00+00:00"
        places = {"from": str(tmp_path / source), "to": str(tmp_path / target)}
        return {"id": source, **places, "at": at}

    moves = [row("a", "b", 1), row("b", "c", 2), row("a", "d", 4), row("c", "a", 5)]
    followed = Followed(moves, WorkspaceScope(tmp_path))
    old, between, late = (
        followed.since(at)("a")
        for at in (None, "2026-12-22T10:03:00+00:00", "2026-12-22T10:06:00+00:00")
    )
    # Renamed twice and then back again; the second file of that name; the one there now.
    assert (old, between, late) == ("a", str(tmp_path / "d"), "a")
    assert followed.renamed == {}


def test_a_failed_registry_write_rolls_back_the_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, source, identity = _registered(tmp_path)
    before = registry.entries()

    def locked(*_: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(ArtifactRegistry, "_save", locked)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.post(f"/api/artifacts/{identity}/rename", json={"name": "archive"})
    assert response.status_code == 409
    assert registry.entries() == before and source.read_bytes().endswith(b"Original")
    assert not source.with_name("archive.md").exists()


def test_stale_menu_rename_cannot_rebind_the_new_owner_of_an_old_path(tmp_path: Path) -> None:
    registry, source, identity = _registered(tmp_path)
    archive = source.rename(source.with_name("archive.md"))
    registry.moved(source, archive, artifact=identity)
    source.write_bytes(b"replacement")
    registry.adopt([str(source)], [str(source.parent)], "second")
    before = registry.entries()

    with pytest.raises(OSError, match="binding changed"):
        registry.moved(source, source.with_name("stale.md"), artifact=identity)
    assert registry.entries() == before


def _exit_during_rename(root: Path, cut: str) -> None:
    import os
    import shutil
    from unittest.mock import patch

    from coscribe.conversation import rename_file
    from coscribe.conversation.artifact_tools import artifact_mover

    source = root / "workspace" / "plan.md"
    move = shutil.move

    def publish(src, dst):
        move(src, dst)
        if cut == "companion" and Path(dst).name == "archive.doc":
            os._exit(73)

    def stop(*args, **kwargs):
        os._exit(73)

    bind = artifact_mover(root / "state")
    with patch.object(shutil, "move", publish), patch.object(ArtifactRegistry, "_save", stop):
        rename_file(source, "archive", bind)


@pytest.mark.parametrize("cut", ["companion", "registry", "external"])
def test_reopen_interrupted_doc_rename(
    tmp_path: Path, cut: str, caplog: pytest.LogCaptureFixture
) -> None:
    import multiprocessing

    from coscribe.tools.office.doc import read_doc_asset

    _, source, identity = _registered(tmp_path)
    target = source.with_name("archive.md")
    source.write_bytes(b"---\ncoscribe: doc\n---\n\n![Plot](plan.doc/assets/plot.png)")
    picture = source.with_suffix(".doc") / "assets" / "plot.png"
    picture.parent.mkdir(parents=True)
    picture.write_bytes(b"original")
    before = {p: p.read_bytes() for p in source.parent.rglob("*") if p.is_file()}
    writer = multiprocessing.get_context("spawn").Process(
        target=_exit_during_rename, args=(tmp_path, cut)
    )
    writer.start()
    writer.join(60)
    if writer.is_alive():
        writer.kill()
        writer.join()
    assert writer.exitcode == 73
    if cut == "external":
        target.write_bytes(b"peer edit")
        ArtifactRegistry(tmp_path / "state")
        assert "recovery needs review" in caplog.text
        assert (tmp_path / "state/doc-rename.json").exists()
        assert target.read_bytes() == b"peer edit"
        return
    registry = ArtifactRegistry(tmp_path / "state")
    assert registry.get(identity)["location"] == str(source)
    # The record of the rename was written before the stop, and goes back with it.
    assert (tmp_path / "state/artifact-moves.json").exists() is (cut == "registry")
    assert registry.moves.rows() == []
    assert not target.exists() and not target.with_suffix(".doc").exists()
    assert {p: p.read_bytes() for p in source.parent.rglob("*") if p.is_file()} == before
    assert read_doc_asset(source, "plan.doc/assets/plot.png") == (b"original", "image/png")


@pytest.mark.parametrize("locked", [False, True])
def test_doc_receipt_is_retired_after_confirmation_or_complete_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, locked: bool
) -> None:
    from coscribe.conversation import rename_file
    from coscribe.tools.office.doc import read_doc_asset

    registry, source, identity = _registered(tmp_path)
    target = source.with_name("archive.md")
    source.write_bytes(b"---\ncoscribe: doc\n---\n\n![Plot](plan.doc/assets/plot.png)")
    picture = source.with_suffix(".doc") / "assets" / "plot.png"
    picture.parent.mkdir(parents=True)
    picture.write_bytes(b"original")
    marker = tmp_path / "state/doc-rename.json"
    save = registry._save

    def confirm(entries):
        assert marker.is_file()
        if locked:
            raise PermissionError("registration locked")
        save(entries)

    monkeypatch.setattr(registry, "_save", confirm)
    if locked:
        with pytest.raises(OSError, match="registration locked"):
            rename_file(source, "archive", registry.mover(identity))
        kept, gone = source, target
    else:
        rename_file(source, "archive", registry.mover(identity))
        kept, gone = target, source
    assert not marker.exists()
    assert not gone.exists() and not gone.with_suffix(".doc").exists()
    assert ArtifactRegistry(tmp_path / "state").get(identity)["location"] == str(kept)
    link = f"{kept.stem}.doc/assets/plot.png"
    assert link.encode() in kept.read_bytes()
    assert read_doc_asset(kept, link) == (b"original", "image/png")
