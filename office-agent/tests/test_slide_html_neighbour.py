"""A saved section next to an SVG page must not force that page to convert too."""

from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image
from pptx import Presentation

from coscribe.tools.office.pptx import (
    DeckChangedError,
    SectionError,
    SlideChanged,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_sections import SECTION
from .test_local_slide_edit import _OTHER, _TITLE, _change, _parts

_TEXT = """<section>
<p id="label" style="left:80px;top:200px;width:720px;height:150px;font-size:40px">
Run rate <b>rose</b> in June</p>
</section>"""


@pytest.mark.parametrize("index", [0, 1])
def test_a_plain_section_keeps_its_place_and_snapshot(tmp_path: Path, index: int) -> None:
    neighbour = "02.html" if index == 0 else "00.html"
    deck = _deck(tmp_path, ("01.svg", _TITLE), (neighbour, _TEXT))
    pages = tmp_path / "pages"
    before, original = _parts(deck), deck.read_bytes()
    read = slide_parts(deck, index, tmp_path, bind_objects=True)
    request = dict(
        version=read["version"],
        source=read["source"].replace("Alpha", "Bravo"),
        resource_root=tmp_path,
        removed_ids=[],
    )
    result = save_slide(deck, index, **request)
    assert result["name"] == "01.svg"
    assert not result["receipt"]["unverified"]
    assert (pages / neighbour).read_text(encoding="utf-8") == _TEXT
    assert Presentation(deck).slides[index].shapes.title.text == "Bravo"
    after, edited = _parts(deck), deck.read_bytes()
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == [f"ppt/slides/slide{index + 1}.xml"]
    with pytest.raises(SlideChanged):
        save_slide(deck, index, **request)

    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    assert (pages / neighbour).read_text(encoding="utf-8") == _TEXT
    with patch("zipfile.time.localtime", return_value=(2007, 10, 10, 8, 9, 10, 2, 283, 0)):
        step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == edited
    assert _parts(deck) == after
    assert build_deck(pages, deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


def test_redo_keeps_the_formatting_and_original_archive_beside_a_section(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.html", _TEXT), ("03.svg", _OTHER))
    before = deck.read_bytes()
    change = _change(deck)
    change["source"] = change["source"].replace("Bravo", "<b>Al</b>pha")
    saved = save_slide(deck, 0, **change)
    assert saved["name"] == "01.svg"
    assert not saved["receipt"]["unverified"]
    edited = deck.read_bytes()

    with patch("zipfile.time.localtime", return_value=(2007, 10, 10, 8, 9, 10, 2, 283, 0)):
        step_history(deck, -1, resource_root=tmp_path, discard=True)
        assert deck.read_bytes() == before
        step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == edited
    assert (tmp_path / "pages/02.html").read_text(encoding="utf-8") == _TEXT
    assert Presentation(deck).slides[0].shapes.title.text_frame.paragraphs[0].runs[0].font.bold


def test_section_with_picture_still_needs_a_full_build(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.html", SECTION))
    result = save_slide(deck, 0, **_change(deck))
    assert result["name"] == "01.html"
    assert (tmp_path / "pages/02.html").read_text(encoding="utf-8") == SECTION


@pytest.mark.parametrize("damage", ["words", "picture"])
def test_neighbour_cannot_change_beneath_the_edit(tmp_path: Path, damage: str) -> None:
    text = _TEXT if damage == "words" else SECTION
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.html", text))
    request = _change(deck)
    if damage == "words":
        (tmp_path / "pages/02.html").write_text(text.replace("June", "July"), encoding="utf-8")
    else:
        Image.new("RGB", (96, 44), "red").save(tmp_path / "pages/assets/photo.png")
    before = _snapshot(tmp_path)
    with pytest.raises((DeckChangedError, SlideChanged, SectionError)):
        save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before
