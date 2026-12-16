"""Reopen a Slides save after the publishing process exits without running cleanup (#1359)."""

import hashlib
import json
import multiprocessing
import os
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import SectionError, read_deck, slide_parts

from .test_deck_edit import _deck
from .test_deck_edit_safety import _edit, _snapshot
from .test_deck_engine_template import _page

_CUTS = (
    "pages/01-title.html",
    "pages/01-title.svg",
    "pages/.history/2",
    "pages/build.json",
    "pages/.history/states.json",
    "deck.pptx",
    "backup-cleanup",
)


def _writer(root: Path, cut: str, renamed: bool) -> None:
    deck = _deck(root, ("01-title.svg", _page()))
    if renamed:
        deck = deck.rename(root / "renamed.pptx")
    replace, unlink = os.replace, Path.unlink

    def install(src, dst):
        replace(src, dst)
        if Path(dst) == root / cut:
            os._exit(73)

    def remove(path, *args, **kwargs):
        unlink(path, *args, **kwargs)
        if path == root / cut:
            os._exit(73)

    rmtree = shutil.rmtree

    def cleanup(path, *args, **kwargs):
        if cut == "backup-cleanup" and Path(path).name.startswith(".slide-backup-"):
            unlink(Path(path) / "01-title.svg")
            os._exit(73)
        rmtree(path, *args, **kwargs)

    with (
        patch.object(os, "replace", install),
        patch.object(Path, "unlink", remove),
        patch.object(shutil, "rmtree", cleanup),
    ):
        _edit(deck)


def _interrupt(root: Path, cut: str, *, renamed: bool = False) -> Path:
    writer = multiprocessing.get_context("spawn").Process(target=_writer, args=(root, cut, renamed))
    writer.start()
    writer.join(90)
    if writer.is_alive():
        writer.kill()
        writer.join()
        pytest.fail(f"Writer did not reach {cut}")
    assert writer.exitcode == 73, f"Writer missed {cut}"
    return root / ("renamed.pptx" if renamed else "deck.pptx")


def _assert_consistent(deck: Path) -> str:
    view = read_deck(deck)
    parts = slide_parts(deck, 0, deck.parent)
    folder = deck.parent / "pages"
    [slide] = Presentation(str(deck)).slides
    [title] = [s.text for s in slide.shapes if s.has_text_frame and s.text]
    assert title in ("第三季度汇报", "Edited")
    edited = title == "Edited"
    page = folder / ("01-title.html" if edited else "01-title.svg")
    assert set(folder.glob("01-title.*")) == {page}
    assert not view["changed"] and view["slides"][0]["name"] == parts["name"] == page.name
    text = page.read_text(encoding="utf-8")
    assert title in text and title in parts["source"]
    manifest = json.loads((folder / "build.json").read_bytes())
    [entry] = manifest["pages"]
    assert entry["page"] == page.name
    assert entry["source"] == hashlib.sha256(text.encode()).hexdigest()
    history = folder / ".history"
    log = json.loads((history / "states.json").read_bytes())
    assert log["at"] == int(edited) and len(log["states"]) == int(edited) + 1
    current = history / log["states"][log["at"]]["dir"]
    assert (current / page.name).read_bytes() == page.read_bytes()
    assert {d.name for d in history.iterdir() if d.is_dir()} == {s["dir"] for s in log["states"]}
    assert not list(deck.parent.rglob(".slide-edit-*"))
    assert not list(deck.parent.rglob(".slide-backup-*"))
    return title


@pytest.mark.parametrize("cut", _CUTS)
def test_next_reader_sees_a_whole_revision(tmp_path: Path, cut: str) -> None:
    # Only the spawned writer has touched this deck. Either reader can be first after a crash.
    deck = _interrupt(tmp_path, cut)
    if cut in ("pages/01-title.svg", "pages/.history/states.json"):
        slide_parts(deck, 0, tmp_path)
    title = _assert_consistent(deck)
    if cut in ("deck.pptx", "backup-cleanup"):
        assert title == "Edited"


def test_output_lock_restores_the_original_then_an_ordinary_save_commits(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01-title.svg", _page()))
    before = _snapshot(tmp_path)
    replace = os.replace

    def locked(src, dst):
        if Path(dst) == deck:
            raise PermissionError("open in PowerPoint")
        replace(src, dst)

    with patch.object(os, "replace", locked), pytest.raises(PermissionError):
        _edit(deck)
    assert _snapshot(tmp_path) == before
    assert _assert_consistent(deck) == "第三季度汇报"
    _edit(deck)
    assert _assert_consistent(deck) == "Edited"


def test_a_later_edit_stops_recovery_before_it_replaces_anything(tmp_path: Path) -> None:
    deck = _interrupt(tmp_path, "pages/build.json")
    page = tmp_path / "pages/01-title.html"
    page.write_bytes(page.read_bytes().replace(b"Edited", b"External"))
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError) as stopped:
        read_deck(deck)
    [backup] = page.parent.glob(".slide-backup-*")
    assert str(backup) in str(stopped.value)
    assert _snapshot(tmp_path) == before


def test_interrupted_snapshot_rollback_can_reopen_again(tmp_path: Path) -> None:
    deck = _interrupt(tmp_path, "pages/.history/2")
    snapshot = tmp_path / "pages/.history/2"
    rmtree = shutil.rmtree

    def stop_after_one_file(path, *args, **kwargs):
        folder = Path(path)
        if folder == snapshot or folder.name.startswith(".slide-backup-"):
            next(folder.rglob("01-title.html")).unlink()
            raise SystemExit
        rmtree(path, *args, **kwargs)

    with patch.object(shutil, "rmtree", stop_after_one_file), pytest.raises(SystemExit):
        read_deck(deck)
    assert _assert_consistent(deck) == "第三季度汇报"


def test_recover_first_edit_after_external_rename(tmp_path: Path) -> None:
    deck = _interrupt(tmp_path, "pages/01-title.svg", renamed=True)
    assert _assert_consistent(deck) == "第三季度汇报"
    manifest = json.loads((tmp_path / "pages" / "build.json").read_bytes())
    assert Path(manifest["deck"]).name == "deck.pptx"
