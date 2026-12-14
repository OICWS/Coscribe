"""A change outside the immediate slide links must still protect the saved presentation."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from coscribe.tools.office.pptx import (
    DeckChangedError,
    SectionError,
    add_comment,
    copy_deck,
    move_deck,
    move_slide,
    read_deck,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck, view_edit
from coscribe.tools.office.pptx.engine.build import built_from_pages

from .test_deck_edit import _deck
from .test_deck_edit_safety import _edit, _snapshot
from .test_deck_sections_objects import CHART, TABLE
from .test_deck_view_template import _page


def _change(deck: Path, part: str) -> None:
    with ZipFile(deck) as archive:
        data = {n: archive.read(n) for n in archive.namelist()}
    if part == "size":
        name = "ppt/presentation.xml"
        assert b'cx="12192000"' in data[name]
        data[name] = data[name].replace(b'cx="12192000"', b'cx="9144000"', 1)
    elif part == "theme":
        name = "ppt/theme/theme1.xml"
        assert b"4F81BD" in data[name]
        data[name] = data[name].replace(b"4F81BD", b"BB2233", 1)
    elif part == "workbook":
        (name,) = (n for n in data if n.endswith(".xlsx"))
        workbook = load_workbook(io.BytesIO(data[name]))
        assert workbook.active["B2"].value == 5410
        workbook.active["B2"] = 8765
        updated = io.BytesIO()
        workbook.save(updated)
        workbook.close()
        data[name] = updated.getvalue()
    else:
        assert part == "repack"
    with ZipFile(deck, "w") as archive:
        for name, blob in reversed(list(data.items())):
            archive.writestr(name, blob)


def _title(deck: Path) -> None:
    part = slide_parts(deck, 0, deck.parent)
    save_slide(
        deck,
        0,
        source=part["source"].replace("Results", "Summary"),
        version=part["version"],
        resource_root=deck.parent,
    )


@pytest.mark.parametrize("part", ["size", "theme", "workbook"])
@pytest.mark.parametrize("action", ["save", "move", "undo", "rebuild"])
def test_a_reopened_deck_keeps_an_external_edit(tmp_path: Path, part: str, action: str) -> None:
    deck = _deck(tmp_path, ("01-table.html", TABLE), ("02-chart.html", CHART))
    add_comment(
        deck,
        slide="01-table.html",
        x=0.2,
        y=0.4,
        element="title",
        text="Keep",
        author="A",
        sent=False,
    )
    if action == "undo":
        _title(deck)
    _change(deck, part)
    before = _snapshot(tmp_path)
    opened = read_deck(deck)
    with pytest.raises(DeckChangedError):
        if action == "save":
            _title(deck)
        elif action == "move":
            move_slide(deck, 1, 0, resource_root=tmp_path)
        elif action == "undo":
            step_history(deck, -1, resource_root=tmp_path)
        else:
            build_deck(tmp_path / "pages", deck, resource_root=tmp_path)
    assert opened["changed"]
    assert built_from_pages(deck) is None
    assert _snapshot(tmp_path) == before


def test_repacking_the_same_parts_allows_a_fresh_save(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.html", TABLE), ("02.html", CHART))
    previous = deck.read_bytes()
    _change(deck, "repack")
    assert deck.read_bytes() != previous
    assert not read_deck(deck)["changed"]
    assert built_from_pages(deck) == tmp_path / "pages"
    _title(deck)
    assert "Summary" in slide_parts(deck, 0, tmp_path)["source"]
    assert not read_deck(deck)["changed"]


def test_a_change_while_building_keeps_the_external_file(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    before = _snapshot(tmp_path)

    def external_edit(*args, **kwargs):
        report = build_deck(*args, **kwargs)
        _change(deck, "size")
        before[Path("deck.pptx")] = deck.read_bytes()
        return report

    with patch.object(view_edit, "build_deck", side_effect=external_edit):
        with pytest.raises(DeckChangedError):
            _edit(deck)
    assert Presentation(deck).slide_width == 9144000
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("event", ["edit", "save_as", "delete", "confirmed", "after_compile"])
def test_a_rebuild_only_replaces_the_file_it_saw(tmp_path: Path, event: str) -> None:
    from coscribe.tools.office.pptx.engine import build

    deck = _deck(tmp_path, ("01.svg", _page()))
    folder = tmp_path / "pages"
    original = deck.read_bytes()
    if event == "save_as":
        deck.unlink()
    if event == "confirmed":
        _change(deck, "theme")
    before = _snapshot(tmp_path)
    compile_pages = build.compile_pages

    def external_save(*args, **kwargs):
        if event == "after_compile":
            report = compile_pages(*args, **kwargs)
        if event == "delete":
            deck.unlink()
            del before[Path("deck.pptx")]
        else:
            if event == "save_as":
                deck.write_bytes(original)
            _change(deck, "size")
            before[Path("deck.pptx")] = deck.read_bytes()
        return report if event == "after_compile" else compile_pages(*args, **kwargs)

    with patch.object(build, "compile_pages", side_effect=external_save):
        with pytest.raises(DeckChangedError, match="during"):
            build_deck(folder, deck, resource_root=tmp_path, replace_changes=event == "confirmed")
    assert _snapshot(tmp_path) == before


def test_a_save_immediately_after_publication_is_not_adopted(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.html", TABLE), ("02.html", CHART))
    pages = tmp_path / "pages"
    replace = os.replace

    def external_save(src, dst):
        replace(src, dst)
        if Path(dst) == deck:
            _change(deck, "workbook")

    with patch.object(os, "replace", side_effect=external_save):
        assert build_deck(pages, deck, resource_root=tmp_path).ok
    before = _snapshot(tmp_path)
    assert read_deck(deck)["changed"]
    with pytest.raises(DeckChangedError):
        build_deck(pages, deck, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_a_locked_destination_keeps_the_previous_build(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    pages = tmp_path / "pages"
    (pages / "01.svg").write_text(_page().replace("第三季度汇报", "New"), encoding="utf-8")
    before = _snapshot(tmp_path)
    replace = os.replace

    def locked(src, dst):
        if Path(dst) == deck:
            raise PermissionError("open in PowerPoint")
        replace(src, dst)

    with patch.object(os, "replace", side_effect=locked):
        with pytest.raises(PermissionError):
            build_deck(pages, deck, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before
    assert not list(tmp_path.glob(".pptx-build-*"))


def test_a_changed_package_is_not_claimed_on_rename(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    _change(deck, "theme")
    renamed = deck.rename(tmp_path / "external.pptx")
    before = _snapshot(tmp_path)
    assert built_from_pages(renamed) is None
    assert _snapshot(tmp_path) == before


def test_copy_and_move_carry_the_check_and_a_confirmed_rebuild_renews_it(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    copy = tmp_path / "copy.pptx"
    moved = tmp_path / "moved.pptx"
    copy_deck(deck, copy)
    move_deck(copy, moved)
    folder = built_from_pages(moved)
    assert folder and folder != tmp_path / "pages"
    _change(moved, "size")
    with pytest.raises(DeckChangedError):
        build_deck(folder, moved, resource_root=tmp_path)
    assert build_deck(folder, moved, replace_changes=True, resource_root=tmp_path).ok
    assert not read_deck(moved)["changed"]
    assert not read_deck(deck)["changed"]
    _edit(moved)
    assert "Edited" in slide_parts(moved, 0, tmp_path)["source"]
    assert "Edited" not in slide_parts(deck, 0, tmp_path)["source"]
    _change(moved, "theme")
    assert read_deck(moved)["changed"]


def _legacy(folder: Path) -> None:
    path = folder / "build.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest.pop("package", None)
    path.write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize("section", [True, False])
def test_an_intact_old_build_is_verified_only_on_write(tmp_path: Path, section: bool) -> None:
    page = ("01.html", TABLE) if section else ("01.svg", _page())
    deck = _deck(tmp_path, page)
    _legacy(tmp_path / "pages")
    before = _snapshot(tmp_path)
    read_deck(deck)
    assert _snapshot(tmp_path) == before
    (_title if section else _edit)(deck)
    assert not read_deck(deck)["changed"]
    _change(deck, "theme")
    assert read_deck(deck)["changed"]


def test_missing_evidence_cannot_bless_new_bytes(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    _legacy(tmp_path / "pages")
    _change(deck, "size")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError) as refused:
        _edit(deck)
    assert "PowerPoint" in (refused.value.user_message or "")
    with pytest.raises(DeckChangedError):
        build_deck(tmp_path / "pages", deck, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_only_a_repack_needs_a_full_member_check_on_read(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine import build

    deck = _deck(tmp_path, ("01.svg", _page()))
    with patch.object(build, "package_digest", wraps=build.package_digest) as inspect:
        assert not read_deck(deck)["changed"]
        inspect.assert_not_called()
        _change(deck, "repack")
        assert not read_deck(deck)["changed"]
        inspect.assert_called_once_with(deck)


@pytest.mark.parametrize("invalid", [None, "0" * 64])
def test_a_malformed_receipt_is_not_an_old_build(tmp_path: Path, invalid: str | None) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    path = tmp_path / "pages/build.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**manifest, "package": invalid}), encoding="utf-8")
    before = _snapshot(tmp_path)
    assert read_deck(deck)["changed"]
    with pytest.raises(DeckChangedError):
        _edit(deck)
    assert _snapshot(tmp_path) == before


def test_the_package_does_not_override_a_conflicting_slide_record(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    path = tmp_path / "pages/build.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["pages"][0]["slide"] = "different"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    before = _snapshot(tmp_path)
    assert read_deck(deck)["changed"]
    with pytest.raises(DeckChangedError, match="slides 1 differ"):
        _edit(deck)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("change", ["target", "page"])
def test_a_preview_does_not_adopt_a_new_binding(tmp_path: Path, change: str) -> None:
    from coscribe.tools.office.pptx.engine import view

    deck = _deck(tmp_path, ("01.svg", _page()))
    path = tmp_path / "pages/build.json"

    def read_and_rebind(filename):
        presentation = Presentation(filename)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if change == "target":
            manifest["deck"] = "../other.pptx"
        else:
            manifest["pages"][0]["page"] = "different.svg"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        return presentation

    with patch.object(view, "Presentation", side_effect=read_and_rebind):
        assert read_deck(deck)["changed"]


@pytest.mark.parametrize("change", ["source", "added", "template"])
def test_an_old_build_needs_verified_sources(tmp_path: Path, change: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    folder = tmp_path / "pages"
    _legacy(folder)
    if change == "template":
        path = folder / "build.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**manifest, "template": True}), encoding="utf-8")
    else:
        page = "01.svg" if change == "source" else "02.svg"
        (folder / page).write_text(_page().replace("第三季度汇报", "New"), encoding="utf-8")
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError, match="older build"):
        build_deck(folder, deck, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before
    assert build_deck(folder, deck, replace_changes=True, resource_root=tmp_path).ok
    assert not read_deck(deck)["changed"]


def test_reproduction_is_only_needed_on_the_first_old_edit(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine import build

    deck = _deck(tmp_path, ("01.svg", _page()))
    _legacy(tmp_path / "pages")
    with patch.object(build, "compile_pages", wraps=build.compile_pages) as compile_pages:
        read_deck(deck)
        assert not compile_pages.called
        _edit(deck)
        step_history(deck, -1, resource_root=tmp_path)
        _edit(deck)
        # One probe of the legacy SVG, one ordinary SVG build during undo.
        assert compile_pages.call_count == 2
    assert not read_deck(deck)["changed"]
