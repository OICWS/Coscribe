"""A PowerPoint slide ID names a surviving page even if its position changes."""

import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pytest
from coscribe_pptx.manifest import MANIFEST
from pptx import Presentation

from coscribe.tools.office.pptx import (
    DeckChangedError,
    SlideChanged,
    read_deck,
    save_slide,
    slide_parts,
    slide_svg,
    step_history,
)
from coscribe.tools.office.pptx.engine import file_edit

from .test_current_slide_edit import _rewrite
from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _parts
from .test_powerpoint_history import _PAGE


def _report(root: Path) -> Path:
    return _deck(
        root,
        ("01.svg", _PAGE.replace("Alpha", "Cover")),
        ("02.svg", _PAGE),
        ("03.svg", _PAGE.replace("Alpha", "Summary")),
    )


def _alter(deck: Path, action: str) -> None:
    prs = Presentation(deck)
    slides = prs.slides
    refs = prs._element.sldIdLst
    if action == "hide":
        slides[0]._element.set("show", "0")
    elif action in {"insert", "renumber"}:
        slides.add_slide(prs.slide_layouts[6])
        refs.insert(0, refs[-1])
    elif action == "delete":
        first = refs[0]
        refs.remove(first)
        prs.part.drop_rel(first.rId)
    elif action == "swap":
        refs.insert(0, refs[1])
    elif action == "replace":
        # A replacement can be visually identical and even reuse the same part.
        refs[1].id = 999
    elif action in ("reuse", "copy", "namesake"):
        # Removing the last slide frees its ID, relationship and part name.
        last = refs[-1]
        first_name = slides[-1].shapes[0].name
        refs.remove(last)
        prs.part.drop_rel(last.rId)
        new = slides.add_slide(prs.slide_layouts[6])
        if action == "copy":
            for shape in slides[0].shapes:
                new.shapes._spTree.insert_element_before(deepcopy(shape._element), "p:extLst")
        else:
            box = new.shapes.add_textbox(100, 100, 2500000, 900000)
            box.text = "New slide"
            if action == "namesake":
                box.name = first_name
        assert (new.slide_id, refs[-1].rId) == (last.id, last.rId)
    elif action == "duplicate":
        refs[0].id = refs[1].id
    else:
        assert action == "shared"
        refs[0].rId = refs[1].rId
    prs.save(deck)
    if action == "renumber":
        # PowerPoint can also renumber the stored parts after insertion.
        prs = Presentation(deck)
        assert prs.slides[2].slide_id == 257
        prs.save(deck)


def _request(deck: Path, index: int) -> dict:
    opened = slide_parts(deck, index, deck.parent, bind_objects=True)
    assert "Alpha" in opened["source"]
    return dict(
        source=opened["source"].replace("Alpha", "Bravo"),
        version=opened["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


@pytest.mark.parametrize(
    "action,index,count",
    [("hide", 1, 3), ("insert", 2, 4), ("renumber", 2, 4), ("delete", 0, 2), ("swap", 0, 3)],
)
def test_preview_and_save_follow_the_survivor(
    tmp_path: Path, action: str, index: int, count: int
) -> None:
    deck = _report(tmp_path)
    old = read_deck(deck, tmp_path)["slides"][1]
    _alter(deck, action)
    original, before = deck.read_bytes(), _parts(deck)
    shown = read_deck(deck, tmp_path)
    assert len(shown["slides"]) == count
    slide = shown["slides"][index]
    assert slide["name"] == "02.svg" and slide["slide_id"] == old["slide_id"]
    assert slide["drawingMatchesPage"]
    assert "Alpha" in slide_svg(deck, index, tmp_path)
    request = _request(deck, index)
    assert request["version"] == slide["version"]
    result = save_slide(deck, index, **request)
    assert result["name"] == "02.svg" and result["receipt"]["unverified"] == []
    after = _parts(deck)
    assert before.keys() == after.keys()
    part = "slide3" if action == "renumber" else "slide2"
    assert [k for k in before if before[k] != after[k]] == [f"ppt/slides/{part}.xml"]
    assert "Bravo" in (tmp_path / "pages/02.svg").read_text(encoding="utf-8")
    assert "Bravo" in slide_svg(deck, index, tmp_path)
    assert Presentation(deck).slides[index].shapes.title.text == "Bravo"
    saved = deck.read_bytes()
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == saved


@pytest.mark.parametrize("action", ["replace", "duplicate", "shared"])
def test_an_unbound_target_cannot_inherit_a_page_by_position(tmp_path: Path, action: str) -> None:
    deck = _report(tmp_path)
    _alter(deck, action)
    before = _snapshot(tmp_path)
    with pytest.raises((DeckChangedError, SlideChanged)):
        save_slide(deck, 1, **_request(deck, 1))
    assert before == _snapshot(tmp_path)


@pytest.mark.parametrize("action", ["reuse", "namesake", "copy"])
def test_recycled_last_slide_cannot_borrow_the_old_source(tmp_path: Path, action: str) -> None:
    deck = _report(tmp_path)
    _alter(deck, action)
    before = _snapshot(tmp_path)
    assert read_deck(deck, tmp_path)["slides"][2]["version"] is None
    with pytest.raises(DeckChangedError):
        slide_parts(deck, 2, tmp_path, bind_objects=True)
    assert _snapshot(tmp_path) == before
    save_slide(deck, 1, **_request(deck, 1))
    expected = "Cover" if action == "copy" else "New slide"
    assert Presentation(deck).slides[2].shapes[0].text == expected


def test_a_replacement_after_preview_preserves_the_current_package(tmp_path: Path) -> None:
    deck = _report(tmp_path)
    _alter(deck, "insert")
    request = _request(deck, 2)
    prs = Presentation(deck)
    refs = prs._element.sldIdLst
    refs[2].id = 900
    prs.save(deck)
    before = _snapshot(tmp_path)
    with pytest.raises((DeckChangedError, SlideChanged)):
        save_slide(deck, 2, **request)
    assert before == _snapshot(tmp_path)


def test_the_original_ordinal_cannot_edit_the_new_first_slide(tmp_path: Path) -> None:
    deck = _report(tmp_path)
    _alter(deck, "insert")
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError):
        slide_parts(deck, 0, tmp_path, bind_objects=True)
    assert _snapshot(tmp_path) == before


def _older_build(folder: Path) -> None:
    path = folder / "pages" / MANIFEST
    record = json.loads(path.read_bytes())
    for entry in record["pages"]:
        entry.pop("powerpoint_id", None)
        entry.pop("slide_part", None)
        entry.pop("shape_keys", None)
    path.write_text(json.dumps(record), encoding="utf-8")


@pytest.mark.parametrize("action", ["insert", "renumber"])
def test_older_builds_can_prove_a_surviving_drawing(tmp_path: Path, action: str) -> None:
    deck = _report(tmp_path)
    _older_build(tmp_path)
    _alter(deck, action)
    before = deck.read_bytes()
    assert read_deck(deck, tmp_path)["slides"][2]["drawingMatchesPage"]
    save_slide(deck, 2, **_request(deck, 2))
    assert Presentation(deck).slides[2].shapes.title.text == "Bravo"
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == before


def test_old_build_never_gives_a_replacement_the_old_source(tmp_path: Path) -> None:
    deck = _report(tmp_path)
    _older_build(tmp_path)
    _alter(deck, "replace")
    before = _snapshot(tmp_path)
    assert read_deck(deck, tmp_path)["slides"][1]["version"] is None
    with pytest.raises(DeckChangedError):
        slide_parts(deck, 1, tmp_path, bind_objects=True)
    assert _snapshot(tmp_path) == before


def test_a_repeated_relationship_id_cannot_select_the_last_target(tmp_path: Path) -> None:
    deck = _report(tmp_path)
    _alter(deck, "insert")
    part = "ppt/_rels/presentation.xml.rels"
    rels = ET.fromstring(_parts(deck)[part])
    rels.append(next(r for r in rels if r.get("Target") == "slides/slide2.xml"))
    _rewrite(deck, part, ET.tostring(rels))
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError):
        save_slide(deck, 2, **_request(deck, 2))
    with pytest.raises(DeckChangedError):
        slide_parts(deck, 2, tmp_path, bind_objects=True)
    assert before == _snapshot(tmp_path)


@pytest.mark.parametrize("action", ["hide", "swap"])
def test_the_staged_slide_list_must_still_match_the_preview(tmp_path: Path, action: str) -> None:
    deck = _report(tmp_path)
    _alter(deck, "insert")
    before = _snapshot(tmp_path)
    write = file_edit._write

    def change_list(*args):
        receipt = write(*args)
        _alter(args[-1], action)
        return receipt

    with patch.object(file_edit, "_write", change_list), pytest.raises(DeckChangedError):
        save_slide(deck, 2, **_request(deck, 2))
    assert _snapshot(tmp_path) == before


def test_an_old_preview_cannot_follow_a_reassigned_relationship(tmp_path: Path) -> None:
    deck = _report(tmp_path)
    _alter(deck, "insert")
    old = read_deck(deck, tmp_path)["slides"][2]["pictureRevision"]
    assert old
    # Keep the native ID, member and drawing identical. Only the relationship changes.
    rel = Presentation(deck)._element.sldIdLst[2].rId.encode()
    for part in ("ppt/presentation.xml", "ppt/_rels/presentation.xml.rels"):
        data = _parts(deck)[part].replace(b'"' + rel + b'"', b'"rId200"')
        _rewrite(deck, part, data)
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError):
        slide_svg(deck, 2, tmp_path, old)
    assert before == _snapshot(tmp_path)
    fresh = read_deck(deck, tmp_path)["slides"][2]["pictureRevision"]
    assert fresh != old and "Alpha" in slide_svg(deck, 2, tmp_path, fresh)
    save_slide(deck, 2, **_request(deck, 2))
    assert Presentation(deck)._element.sldIdLst[2].rId == "rId200"
