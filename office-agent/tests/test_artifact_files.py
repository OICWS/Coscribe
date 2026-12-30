"""What the Artifacts menu does to a file: a name is checked, a copy never overwrites, and a
deck's pages folder follows the deck, so the copy and the renamed deck still open in the panel."""

from __future__ import annotations

from pathlib import Path

import pytest

from coscribe.conversation.artifact_files import (
    ArtifactFileError,
    copy_file,
    free_copy_path,
    rename_file,
    renamed_path,
    trash_file,
)
from coscribe.tools.office.pptx import deck_files, read_deck
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_engine import CARDS, COVER


def _deck(tmp_path: Path) -> Path:
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "01-cover.svg").write_text(COVER, encoding="utf-8")
    (folder / "02-cards.svg").write_text(CARDS, encoding="utf-8")
    assert build_deck(folder, tmp_path / "deck.pptx", resource_root=tmp_path).ok
    return tmp_path / "deck.pptx"


@pytest.mark.parametrize("name", ["", "  ", "a/b", "a:b", ".hidden", "ends.", "what?"])
def test_a_name_that_cannot_be_a_file_is_refused(tmp_path: Path, name: str) -> None:
    file = tmp_path / "report.docx"
    file.write_bytes(b"x")
    with pytest.raises(ArtifactFileError):
        renamed_path(file, name)


def test_a_rename_keeps_the_ending_and_never_overwrites(tmp_path: Path) -> None:
    file = tmp_path / "report.docx"
    file.write_bytes(b"x")
    (tmp_path / "taken.docx").write_bytes(b"y")
    assert renamed_path(file, "Plan").name == "Plan.docx"
    assert renamed_path(file, "Plan.docx").name == "Plan.docx"
    with pytest.raises(ArtifactFileError):
        renamed_path(file, "taken")
    assert rename_file(file, "Plan") == tmp_path / "Plan.docx"
    assert not file.exists()


def test_a_copy_takes_the_first_free_name(tmp_path: Path) -> None:
    file = tmp_path / "report.docx"
    file.write_bytes(b"x")
    assert copy_file(file).name == "report copy.docx"
    assert free_copy_path(file).name == "report copy 2.docx"
    assert (tmp_path / "report copy.docx").read_bytes() == b"x"


def test_a_renamed_deck_still_opens_with_its_pages(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    target = rename_file(deck, "Quarter")
    slides = read_deck(target)["slides"]
    assert [s["name"] for s in slides] == ["01-cover.svg", "02-cards.svg"]
    assert not read_deck(target)["changed"]


def test_a_copied_deck_has_its_own_pages(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    twin = copy_file(deck)
    assert twin.name == "deck copy.pptx"
    assert [s["name"] for s in read_deck(twin)["slides"]] == ["01-cover.svg", "02-cards.svg"]
    folders = {f for f in (deck_files(deck)[1], deck_files(twin)[1])}
    assert len(folders) == 2  # not the same folder: editing one leaves the other


@pytest.mark.parametrize("kind", ["deck", "doc"])
def test_a_copy_that_cannot_be_put_on_record_leaves_nothing(tmp_path: Path, kind: str) -> None:
    source = _deck(tmp_path) if kind == "deck" else _doc(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def refuse(copy: Path) -> None:
        assert copy.is_file()
        raise OSError("the record can't be read now")

    with pytest.raises(OSError, match="record"):
        copy_file(source, refuse)
    after = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert after == before


def test_delete_sends_the_deck_and_its_pages_to_the_recycle_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = _deck(tmp_path)
    sent: list[str] = []
    monkeypatch.setattr("send2trash.send2trash", sent.append)
    trash_file(deck)
    assert sent == [str(deck), str(tmp_path / "pages")]


def _doc(tmp_path: Path) -> Path:
    path = tmp_path / "plan.md"
    path.write_text("---\ncoscribe: doc\n---\n\nText.\n", encoding="utf-8")
    side = tmp_path / "plan.doc"
    (side / "assets").mkdir(parents=True)
    (side / "assets" / "a.png").write_bytes(b"png")
    (side / "versions").mkdir()
    (side / "versions" / "1.md").write_text("old", encoding="utf-8")
    (side / "comments.json").write_text('{"comments": []}', encoding="utf-8")
    return path


def test_a_renamed_doc_takes_its_side_folder_with_it(tmp_path: Path) -> None:
    target = rename_file(_doc(tmp_path), "launch")

    assert target.name == "launch.md" and not (tmp_path / "plan.doc").exists()
    assert (tmp_path / "launch.doc" / "comments.json").is_file()
    assert (tmp_path / "launch.doc" / "assets" / "a.png").is_file()


def test_a_doc_is_not_renamed_over_another_docs_folder(tmp_path: Path) -> None:
    (tmp_path / "launch.doc").mkdir()

    with pytest.raises(ArtifactFileError):
        renamed_path(_doc(tmp_path), "launch")


def test_a_copied_doc_has_its_pictures_but_not_the_comments_or_versions(tmp_path: Path) -> None:
    copy = copy_file(_doc(tmp_path))

    side = tmp_path / "plan copy.doc"
    assert copy.name == "plan copy.md" and (side / "assets" / "a.png").is_file()
    assert not (side / "comments.json").exists() and not (side / "versions").exists()
    assert (tmp_path / "plan.doc" / "comments.json").is_file()


@pytest.mark.parametrize("marked", [False, True])
def test_html_trashes_datasets_only_for_a_dashboard(tmp_path, monkeypatch, marked):
    page = tmp_path / "sales.html"
    page.write_text(
        '<meta name="coscribe" content="dashboard">' if marked else "<html>", encoding="utf-8"
    )
    folder = tmp_path / "sales.dashboard"
    folder.mkdir()
    sent = []
    monkeypatch.setattr("send2trash.send2trash", sent.append)
    trash_file(page)
    assert sent == ([str(page), str(folder)] if marked else [str(page)])


def test_duplicate_retries_a_name_taken_after_selection(tmp_path, monkeypatch):
    from coscribe.conversation import artifact_files

    source = tmp_path / "report.docx"
    source.write_bytes(b"source")
    taken = tmp_path / "report copy.docx"

    def choose(path):
        selected = free_copy_path(path)
        if selected == taken:
            selected.write_bytes(b"other task")
        return selected

    monkeypatch.setattr(artifact_files, "free_copy_path", choose)
    assert copy_file(source).read_bytes() == b"source"
    assert taken.read_bytes() == b"other task"


@pytest.mark.parametrize("operation", ["copy", "trash"])
def test_artifact_action_cannot_observe_a_save_in_progress(tmp_path, monkeypatch, operation):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from coscribe.tools import document_files

    page = _doc(tmp_path)
    picture = tmp_path / "plan.doc/assets/a.png"
    writing, resume = Event(), Event()
    observed = []

    def recycle(location):
        if Path(location) == page:
            observed.append((page.read_bytes(), picture.read_bytes()))

    def save():
        with document_files.reserve_files(page):
            document_files.publish_text(page, "new")
            writing.set()
            assert resume.wait(10)
            picture.write_bytes(b"new image")

    monkeypatch.setattr("send2trash.send2trash", recycle)
    action = copy_file if operation == "copy" else trash_file
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(save)
        try:
            assert writing.wait(10)
            with pytest.raises(OSError, match="revision conflict"):
                action(page)
            assert not observed and not (tmp_path / "plan copy.md").exists()
        finally:
            resume.set()
        future.result()
    if operation == "copy":
        twin = copy_file(page)
        observed.append((twin.read_bytes(), (tmp_path / "plan copy.doc/assets/a.png").read_bytes()))
    else:
        trash_file(page)
    assert observed == [(b"new", b"new image")]


@pytest.mark.parametrize("operation", ["copy", "trash"])
def test_artifact_failure_preserves_document_and_contents(tmp_path, monkeypatch, operation):
    import shutil

    page = _doc(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def fail(*args, **kwargs):
        raise OSError("injected")

    def recycle(location):
        if Path(location) == page:
            page.unlink()
        else:
            fail()

    if operation == "trash":
        monkeypatch.setattr("send2trash.send2trash", recycle)
    else:
        monkeypatch.setattr(shutil, "copytree", fail)
    with pytest.raises(OSError, match="injected"):
        (copy_file if operation == "copy" else trash_file)(page)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert set(tmp_path.iterdir()) == {page, tmp_path / "plan.doc"}


def test_recycle_clears_read_only_on_backup_only(tmp_path, monkeypatch):
    import os
    import shutil
    import stat

    page = _doc(tmp_path)
    picture = tmp_path / "plan.doc/assets/a.png"
    cleanup = shutil.rmtree
    monkeypatch.setattr("send2trash.send2trash", lambda _: None)

    def simulate_windows(folder, *, onerror):
        for copy in (folder / "0", folder / "1/assets/a.png"):
            assert not copy.stat().st_mode & stat.S_IWRITE
            onerror(os.unlink, str(copy), (PermissionError, PermissionError("read-only"), None))
            assert not copy.exists()
        cleanup(folder)

    monkeypatch.setattr(shutil, "rmtree", simulate_windows)
    try:
        for original in (page, picture):
            original.chmod(stat.S_IREAD)
        trash_file(page)
        assert not list(tmp_path.glob(".coscribe-trash-*"))
        for original in (page, picture):
            assert not original.stat().st_mode & stat.S_IWRITE
    finally:
        for original in (page, picture):
            original.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_failed_backup_cleanup_is_reported(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("cleanup refused")

    monkeypatch.setattr("send2trash.send2trash", lambda _: None)
    monkeypatch.setattr("shutil.rmtree", fail)
    with pytest.raises(OSError, match="cleanup refused"):
        trash_file(_doc(tmp_path))
