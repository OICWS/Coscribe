"""A Slides panel receipt describes only the operation that the user submitted."""

from pathlib import Path

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import (
    SectionError,
    move_slide,
    save_slide,
    slide_parts,
    step_history,
)

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_view_template import _build, _page, _template
from .tools.office.pptx.test_verified_edits import _change_member


def deck_pair(root: Path, template: bool = False) -> Path:
    other = _page('data-template-slide="2"' if template else "").replace("第三季度汇报", "Other")
    if template:
        _template(root / "t.pptx")
        return _build(root, _page('data-template-slide="1"'), other)
    return _deck(root, ("01.svg", _page()), ("02.svg", other))


def _save(deck: Path) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    return save_slide(
        deck,
        0,
        source=slide["source"].replace("第三季度汇报", "Edited"),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


@pytest.mark.parametrize("template", [False, True])
def test_panel_text_receipt_and_reversible_history(tmp_path: Path, template: bool) -> None:
    deck = deck_pair(tmp_path, template)
    receipt = _save(deck)["receipt"]
    assert "text slide 1 object title" in receipt["requested"]
    assert receipt["collateral"] == []
    assert all("slide 2" not in field for field in receipt["requested"])
    for step, title in [(-1, "第三季度汇报"), (1, "Edited")]:
        result = step_history(deck, step, resource_root=tmp_path)
        assert "slide 1" in " ".join(result["receipt"]["requested"])
        assert result["receipt"]["collateral"] == []
        assert Presentation(deck).slides[0].shapes[-1].text == title


@pytest.mark.parametrize("template", [False, True])
@pytest.mark.parametrize("action", ["edit", "undo", "redo"])
def test_panel_protects_other_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, template: bool, action: str
) -> None:
    deck = deck_pair(tmp_path, template)
    if action != "edit":
        _save(deck)
    if action == "redo":
        step_history(deck, -1, resource_root=tmp_path)
    before = _snapshot(tmp_path)
    _change_member(monkeypatch, "ppt/slides/slide2.xml", b"Other", b"Lost")
    with pytest.raises(SectionError, match="collateral"):
        if action == "edit":
            _save(deck)
        else:
            step_history(deck, -1 if action == "undo" else 1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_reorder_keeps_the_contents_with_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = deck_pair(tmp_path)
    receipt: dict[str, list[str]] = {}
    move_slide(deck, 0, 1, resource_root=tmp_path, receipt=receipt)
    assert "move slide 1 to 2" in receipt["requested"]
    assert [s.shapes[-1].text for s in Presentation(deck).slides] == ["Other", "第三季度汇报"]
    assert "slide order" in step_history(deck, -1, resource_root=tmp_path)["receipt"]["requested"]
    assert "slide order" in step_history(deck, 1, resource_root=tmp_path)["receipt"]["requested"]
    before = _snapshot(tmp_path)
    _change_member(monkeypatch, "ppt/slides/slide2.xml", b"Other", b"Lost")
    with pytest.raises(SectionError, match="collateral"):
        move_slide(deck, 0, 1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_another_object_on_the_edited_page_is_not_in_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subtitle = '<text id="subtitle" x="64" y="300" font-size="24">Keep this text</text>'
    deck = _deck(tmp_path, ("01.svg", _page(body=subtitle)))
    before = _snapshot(tmp_path)
    _change_member(monkeypatch, "ppt/slides/slide1.xml", b"Keep this text", b"Wrong object")
    with pytest.raises(SectionError, match="collateral"):
        _save(deck)
    assert _snapshot(tmp_path) == before
