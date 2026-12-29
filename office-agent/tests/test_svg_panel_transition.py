"""Changing a transition in the Properties panel keeps the source and drawing."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from lxml import etree
from pptx import Presentation

from coscribe.tools.office.pptx import (
    SectionError,
    SlideChanged,
    read_deck,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER, _parts
from .test_svg_transition_tool import _PAGE, _call


def _request(deck: Path, name: str | None) -> dict:
    read = slide_parts(deck, 0, deck.parent, bind_objects=True)
    page = etree.fromstring(read["source"].encode())
    if name is None:
        page.attrib.pop("data-transition", None)
    else:
        page.set("data-transition", name)
    return dict(
        source=etree.tostring(page, encoding="unicode"),
        version=read["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


@pytest.mark.parametrize(
    ("name", "native"), [("magic", "morph"), ("fade", "fade"), ("push", "push")]
)
def test_panel_transition_changes_only_one_slide_and_undo_is_exact(
    tmp_path: Path, name: str, native: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original, prior = deck.read_bytes(), _parts(deck)
    request = _request(deck, name)
    saved = save_slide(deck, 0, **request)
    assert saved["name"] == "01.svg"
    assert etree.parse(tmp_path / "pages/01.svg").getroot().get("data-transition-ms") == "700"
    edited, after = deck.read_bytes(), _parts(deck)
    assert after.keys() == prior.keys()
    assert [n for n in prior if prior[n] != after[n]] == ["ppt/slides/slide1.xml"]
    assert read_deck(deck)["slides"][0]["transition"] == native
    assert f'data-transition="{name}"' in slide_parts(deck, 0, tmp_path)["source"]
    assert any(shape.name == "insight" for shape in Presentation(deck).slides[0].shapes)
    with pytest.raises(SlideChanged):
        save_slide(deck, 0, **request)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    # A chart workbook must keep the dates from the edited deck on redo.
    with patch("xlsxwriter.core.datetime") as clock:
        clock.now.return_value = datetime(2007, 10, 10, tzinfo=UTC)
        step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == edited
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck)["ppt/slides/slide1.xml"] == after["ppt/slides/slide1.xml"]


def test_panel_can_replace_then_remove_a_tool_transition(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    _call(deck, "morph")
    assert 'data-transition="magic"' in slide_parts(deck, 0, tmp_path)["source"]
    assert save_slide(deck, 0, **_request(deck, "push"))["name"] == "01.svg"
    page = tmp_path / "pages/01.svg"
    assert etree.parse(page).getroot().get("data-transition-ms") == "800"
    assert read_deck(deck)["slides"][0]["transition"] == "push"
    before = deck.read_bytes()
    assert save_slide(deck, 0, **_request(deck, None))["name"] == "01.svg"
    assert "data-transition" not in page.read_text(encoding="utf-8")
    assert read_deck(deck)["slides"][0]["transition"] is None
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == before


def test_a_panel_transition_cannot_change_the_duration(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine import local_edit

    # The panel changes only the effect. A page without an explicit duration
    # uses the SVG default (one second) even when the effect is replaced.
    svg = _PAGE.replace("<svg ", '<svg data-transition="fade" ', 1)
    deck = _deck(tmp_path, ("01.svg", svg))
    request = _request(deck, "push")
    before = _snapshot(tmp_path)
    with patch.object(local_edit, "set_slide_transition"), pytest.raises(SectionError):
        save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before
    assert save_slide(deck, 0, **request)["name"] == "01.svg"
    assert etree.parse(tmp_path / "pages/01.svg").getroot().get("data-transition-ms") == "1000"


def test_transition_cannot_authorise_new_words(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    _call(deck)
    before = _snapshot(tmp_path)
    request = _request(deck, "push")
    request["source"] = request["source"].replace("Sales", "Not requested")
    with pytest.raises(SectionError):
        save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before


def test_mentioning_the_attribute_cannot_clear_an_unlisted_transition(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE.replace(">Sales<", ">data-transition<")))
    _call(deck, "wipe")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        save_slide(deck, 0, **_request(deck, None))
    assert _snapshot(tmp_path) == before
