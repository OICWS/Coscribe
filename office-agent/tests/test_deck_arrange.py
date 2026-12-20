"""The Slides panel's changes to a deck's slides as a whole (design §7): a new slide, a copy, a
move and a delete each renumber the pages, keep their comments on them and rebuild the deck."""

from __future__ import annotations

from pathlib import Path

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import (
    DeckChangedError,
    SectionError,
    add_comment,
    delete_slide,
    duplicate_slide,
    insert_slide,
    move_slide,
    read_comments,
    read_deck,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_engine import CARDS, COVER

NEW = (
    '<section style="background:#FFFFFF"><h1 id="title" '
    'style="left:96px;top:96px;width:1200px;height:100px">New</h1></section>'
)


def _deck(tmp_path: Path) -> Path:
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "01-cover.svg").write_text(COVER, encoding="utf-8")
    (folder / "02-cards.svg").write_text(CARDS, encoding="utf-8")
    assert build_deck(folder, tmp_path / "deck.pptx", resource_root=tmp_path).ok
    return tmp_path / "deck.pptx"


def _names(deck: Path) -> list[str]:
    return [s["name"] for s in read_deck(deck)["slides"]]


def test_a_new_slide_goes_after_the_current_one(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    assert insert_slide(deck, 0, NEW, resource_root=tmp_path) == 1
    assert _names(deck) == ["01-cover.svg", "02-slide.html", "03-cards.svg"]
    assert len(Presentation(str(deck)).slides) == 3 and not read_deck(deck)["changed"]
    assert insert_slide(deck, -1, NEW, resource_root=tmp_path) == 0
    assert _names(deck)[0] == "01-slide.html"


def test_a_copy_a_move_and_a_delete_keep_comments_on_their_slides(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    fields = {"x": 0.5, "y": 0.5, "element": "", "author": "ana", "sent": False}
    add_comment(deck, slide="02-cards", text="on the cards", **fields)
    add_comment(deck, slide="01-cover", text="on the cover", **fields)

    assert duplicate_slide(deck, 0, resource_root=tmp_path) == 1
    assert _names(deck) == ["01-cover.svg", "02-cover-copy.svg", "03-cards.svg"]
    assert move_slide(deck, 2, 0, resource_root=tmp_path) == 0
    assert _names(deck) == ["01-cards.svg", "02-cover.svg", "03-cover-copy.svg"]
    assert {c["text"]: c["slide"] for c in read_comments(deck)} == {
        "on the cards": "01-cards",
        "on the cover": "02-cover",
    }
    assert delete_slide(deck, 1, resource_root=tmp_path) == 1
    assert _names(deck) == ["01-cards.svg", "02-cover-copy.svg"]
    assert [c["text"] for c in read_comments(deck)] == ["on the cards"]
    assert not list((tmp_path / "pages").glob(".arranging-*"))


def test_the_last_slide_stays_and_a_deck_changed_outside_is_left_alone(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    delete_slide(deck, 1, resource_root=tmp_path)
    with pytest.raises(ValueError):
        delete_slide(deck, 0, resource_root=tmp_path)
    with pytest.raises(IndexError):
        move_slide(deck, 5, 0, resource_root=tmp_path)
    prs = Presentation(str(deck))
    prs.slides[0].shapes.add_textbox(0, 0, 10, 10).text = "typed in PowerPoint"
    prs.save(str(deck))
    with pytest.raises(DeckChangedError):
        insert_slide(deck, 0, NEW, resource_root=tmp_path)
    assert _names(deck) == ["01-cover.svg"]


def test_insert_cannot_resize_an_unmarked_deck(tmp_path: Path) -> None:
    folder = tmp_path / "pages"
    folder.mkdir()
    original = folder / "01-first.html"
    original.write_text("<section/>", encoding="utf-8")
    deck = tmp_path / "deck.pptx"
    assert build_deck(folder, deck, resource_root=tmp_path).ok
    before = deck.read_bytes()
    with pytest.raises(SectionError, match="cannot change the deck size"):
        insert_slide(deck, 0, '<section data-page-size="1600x900"/>', resource_root=tmp_path)
    assert deck.read_bytes() == before
    assert list(folder.glob("*.html")) == [original]
    assert original.read_text(encoding="utf-8") == "<section/>"


@pytest.mark.parametrize("action", ["insert", "duplicate"])
@pytest.mark.parametrize("fault", ["text", "chart"])
def test_new_slide_is_checked_against_its_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str, fault: str
) -> None:
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from .test_deck_edit import _deck as section_deck
    from .test_deck_edit_safety import _snapshot
    from .test_deck_sections_objects import CHART

    deck = section_deck(tmp_path, ("01.html", CHART if action == "duplicate" else NEW))
    receipt: dict = {}

    def add() -> int:
        if action == "duplicate":
            return duplicate_slide(deck, 0, resource_root=tmp_path, receipt=receipt)
        return insert_slide(deck, 0, CHART, resource_root=tmp_path, receipt=receipt)

    capture = PanelCheck.capture

    def corrupted(check, prs):
        slide = prs.slides[1]
        if fault == "text":
            assert slide.shapes[0].text == "Results"
            slide.shapes[0].text = "Wrong title"
        else:
            chart = slide.shapes[1].chart_part
            assert b">5410<" in chart.blob
            chart.blob = chart.blob.replace(b">5410<", b">9000<")
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", corrupted)
        with pytest.raises(SectionError, match="collateral"):
            add()
    assert _snapshot(tmp_path) == before
    assert receipt == {}

    assert add() == 1
    expected = "duplicate slide 1" if action == "duplicate" else "insert slide 2"
    assert receipt["requested"] == [expected]
    assert receipt["collateral"] == []
    saved = Presentation(deck).slides[1]
    assert saved.shapes[0].text == "Results"
    assert list(saved.shapes[1].chart.series[0].values) == [5410, 2120]


@pytest.mark.parametrize("fault", ["style", "relationship"])
def test_insert_authorizes_only_the_structural_presentation_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from .test_deck_edit_safety import _snapshot

    deck = _deck(tmp_path)
    capture = PanelCheck.capture

    def corrupted(check, prs):
        if fault == "style":
            [style] = prs.element.xpath("./p:defaultTextStyle/a:lvl1pPr/a:defRPr")
            assert style.get("sz") != "7200"
            style.set("sz", "7200")
        else:
            prs.part.relate_to("https://example.com/unrelated", RT.HYPERLINK, is_external=True)
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", corrupted)
        with pytest.raises(SectionError, match="collateral.*presentation"):
            insert_slide(deck, 0, NEW, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before

    receipt = {}
    assert insert_slide(deck, 0, NEW, resource_root=tmp_path, receipt=receipt) == 1
    assert receipt["requested"] == ["insert slide 2"]
    assert not receipt["collateral"]
