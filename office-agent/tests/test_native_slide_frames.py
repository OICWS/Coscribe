"""Move and resize native objects by ID, including an entire named group."""

import json
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from coscribe_pptx import EditOperation, VerificationError, edit_deck, editing, inspect_deck
from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches

from .test_deck_native_edit import _deck, _edit
from .test_local_slide_edit import _parts

_MOVE = '{"left":810000,"top":-12000}'
_SIZE = '{"width":3200000,"height":1400000}'


def _group(deck: Path) -> int:
    prs = Presentation(deck)
    card = prs.slides[0].shapes.add_group_shape()
    card.name = "Quarterly totals"
    card.shapes.add_shape(MSO_SHAPE.RECTANGLE, 1200000, 2600000, 4200000, 1600000)
    box = card.shapes.add_textbox(1420000, 2800000, 3600000, 1020000)
    box.text = "55.4%    目标达成率"
    prs.save(deck)
    return card.shape_id


def test_frame_edits_change_only_the_expected_edges_and_restore_exactly(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    before, old = deck.read_bytes(), _parts(deck)
    result = _edit(deck, "move", _MOVE)
    assert sorted(result["receipt"]["requested"]) == [
        "left slide 1 shape 2",
        "top slide 1 shape 2",
    ]
    after = _parts(deck)
    assert after.keys() == old.keys()
    assert [k for k in old if after[k] != old[k]] == ["ppt/slides/slide1.xml"]
    assert not result["receipt"]["collateral"]
    moved = deck.read_bytes()
    _edit(deck, "resize", _SIZE)
    shape = Presentation(deck).slides[0].shapes[0]
    assert (shape.left, shape.top, shape.width, shape.height) == (810000, -12000, 3200000, 1400000)
    assert shape.text == "Before"
    _edit(deck, "undo")
    assert deck.read_bytes() == moved
    _edit(deck, "undo")
    assert deck.read_bytes() == before
    _edit(deck, "redo")
    assert deck.read_bytes() == moved


def test_group_frame_keeps_child_coordinates_and_slide_identity(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    number = _group(deck)
    prs = Presentation(deck)
    ids = prs._element.sldIdLst
    ids.insert(0, ids[1])
    prs.save(deck)
    data = deck.read_bytes()
    snapshot = inspect_deck(data, include_tree=True)
    target = snapshot.slides[1]
    assert target.id == 256
    group = next(n for n in target.tree if n.key == f"native:{number}")
    assert group.actions == ("move", "resize")
    children = [n for n in target.tree if n.parent == group.key]
    assert len(children) == 2 and all(not n.actions for n in children)
    edits = [EditOperation(256, a, number, s) for a, s in [("move", _MOVE), ("resize", _SIZE)]]
    done = edit_deck(data, snapshot.revision, edits)
    assert done.changed_members == ("ppt/slides/slide1.xml",)
    saved = inspect_deck(done.data, include_tree=True).slides[1]
    after = [n for n in saved.tree if n.parent == group.key]
    assert [c.local_box for c in children] == [c.local_box for c in after]
    assert [c.world_box for c in children] != [c.world_box for c in after]
    assert saved.objects[-1].name == "Quarterly totals"


@pytest.mark.parametrize("lock", ["noMove", "noResize", "noSelect", "noChangeAspect"])
def test_locked_properties_are_checked_again_at_save(tmp_path: Path, lock: str) -> None:
    deck = _deck(tmp_path)
    prs = Presentation(deck)
    shape = prs.slides[0].shapes[0]
    (holder,) = shape._element.xpath("./p:nvSpPr/p:cNvSpPr")
    etree.SubElement(holder, "{http://schemas.openxmlformats.org/drawingml/2006/main}spLocks").set(
        lock, "1"
    )
    prs.save(deck)
    data = deck.read_bytes()
    snap = inspect_deck(data)
    actions = snap.slides[0].objects[0].actions
    assert ("move" in actions) == (lock not in {"noMove", "noSelect"})
    assert ("resize" in actions) == (lock not in {"noResize", "noSelect"})
    op = ("move", _MOVE) if lock == "noMove" else ("resize", _SIZE)
    with pytest.raises(ValueError):
        _edit(deck, *op)
    assert deck.read_bytes() == data
    if lock == "noChangeAspect":
        _edit(deck, "resize", json.dumps({"width": Inches(6), "height": Inches(2)}))


@pytest.mark.parametrize(
    "value",
    [
        '{"width":1,"height":0}',
        '{"width":1,"height":true}',
        '{"width":1.2,"height":44444}',
        '{"width":1,"height":44444,"left":6}',
        '{"width":123456789123456,"height":1}',
        "[]",
    ],
)
def test_invalid_resize_cannot_change_the_deck(tmp_path: Path, value: str) -> None:
    deck = _deck(tmp_path)
    data = deck.read_bytes()
    with pytest.raises(ValueError):
        _edit(deck, "resize", value)
    assert deck.read_bytes() == data


def test_move_does_not_authorise_an_unexpected_resize(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    original = deck.read_bytes()
    original_write = editing.write_parts

    def tamper(package: ZipFile, result: ZipFile, changes: dict[str, bytes]) -> None:
        parts = dict(changes)
        slide = "ppt/slides/slide1.xml"
        parts[slide] = parts[slide].replace(b'cx="2743200"', b'cx="2743300"')
        assert parts[slide] != changes[slide]
        original_write(package, result, parts)

    with patch.object(editing, "write_parts", tamper), pytest.raises(VerificationError):
        _edit(deck, "move", _MOVE)
    assert deck.read_bytes() == original
