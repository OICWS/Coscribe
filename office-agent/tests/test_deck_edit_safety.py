"""The last readable revision survives a refused panel change."""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import (
    SectionError,
    delete_slide,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import view_edit

from .test_deck_edit import _deck
from .test_deck_view_template import _build, _page, _template


def _snapshot(root: Path) -> dict[Path, bytes]:
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _edit(deck: Path) -> None:
    slide = slide_parts(deck, 0, deck.parent)
    save_slide(
        deck,
        0,
        source=slide["source"].replace("第三季度汇报", "Edited"),
        version=slide["version"],
        resource_root=deck.parent,
    )


def test_deleting_a_template_slide_cannot_strip_the_cover(tmp_path: Path) -> None:
    _template(tmp_path / "t.pptx")
    deck = _build(tmp_path, _page('data-template-slide="1"'), _page('data-template-slide="2"'))
    cover = ["panel", "logo", "title"]
    assert delete_slide(deck, 1, resource_root=tmp_path) == 0
    slides = Presentation(deck).slides
    assert len(slides) == 1
    assert [s.name for s in slides[0].shapes] == cover
    step_history(deck, -1, resource_root=tmp_path)
    slides = Presentation(deck).slides
    assert [[s.name for s in slide.shapes] for slide in slides] == [cover, ["band", "title"]]
    assert slides[0].shapes[1].image.blob


def test_deleting_a_slide_refuses_a_changed_template(tmp_path: Path) -> None:
    _template(tmp_path / "t.pptx")
    deck = _build(tmp_path, _page('data-template-slide="1"'), _page('data-template-slide="2"'))
    Presentation().save(tmp_path / "t.pptx")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        delete_slide(deck, 1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_incompatible_canvas_on_an_untouched_slide_blocks_save(tmp_path: Path) -> None:
    page = _page().replace("1280 720", "1920 1200").replace('x="64"', 'x="1500"')
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", page))
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        _edit(deck)
    assert _snapshot(tmp_path) == before


def test_save_identifies_an_incompatible_submitted_canvas(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    slide = slide_parts(deck, 0, tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError) as refused:
        save_slide(
            deck,
            0,
            version=slide["version"],
            resource_root=tmp_path,
            source=slide["source"].replace("<section", '<section data-page-size="1600x900"', 1),
        )
    assert refused.value.reason == "slide_canvas"
    assert refused.value.slide == 1
    assert _snapshot(tmp_path) == before


def test_missing_asset_blocks_save_until_restored(tmp_path: Path) -> None:
    image = '<image href="assets/photo.png" width="190" height="150" x="400" y="320"/>'
    deck = _deck(tmp_path, ("01.svg", _page(body=image)))
    slide = slide_parts(deck, 0, tmp_path)
    photo = tmp_path / "pages/assets/photo.png"
    photo.rename(tmp_path / "moved.png")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        save_slide(
            deck,
            0,
            source=slide["source"].replace("第三季度汇报", "Edited"),
            version=slide["version"],
            resource_root=tmp_path,
        )
    assert _snapshot(tmp_path) == before
    (tmp_path / "moved.png").rename(photo)
    _edit(deck)
    assert "Edited" in slide_parts(deck, 0, tmp_path)["source"]


def test_build_failure_leaves_original_svg_readable(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    before = _snapshot(tmp_path)
    with patch.object(view_edit, "build_deck", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            _edit(deck)
    assert _snapshot(tmp_path) == before
    _edit(deck)
    step_history(deck, -1, resource_root=tmp_path)
    assert slide_parts(deck, 0, tmp_path)["kind"] == "page"


@pytest.mark.parametrize("operation", ["edit", "delete", "undo"])
def test_locked_output_rolls_back_sources_comments_and_history(
    tmp_path: Path, operation: str
) -> None:
    from coscribe.tools.office.pptx import add_comment
    from coscribe.tools.office.pptx.engine import panel_revision

    deck = _deck(tmp_path, ("01.svg", _page()), ("02.svg", _page()))
    add_comment(
        deck, slide="01", x=0.2, y=0.4, element="title", text="Keep", author="A", sent=False
    )
    if operation == "undo":
        _edit(deck)
    before = _snapshot(tmp_path)
    replace = panel_revision.replace_with_retry

    def locked(src: Path, dst: Path) -> None:
        if dst == deck:
            raise PermissionError("open in PowerPoint")
        replace(src, dst)

    def change() -> None:
        if operation == "edit":
            _edit(deck)
        elif operation == "delete":
            delete_slide(deck, 0, resource_root=tmp_path)
        else:
            step_history(deck, -1, resource_root=tmp_path)

    with patch.object(panel_revision, "replace_with_retry", locked):
        with pytest.raises(PermissionError):
            change()
    assert _snapshot(tmp_path) == before
    change()
    assert _snapshot(tmp_path) != before


def test_a_short_text_box_still_reports_layout_advice(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    read = slide_parts(deck, 0, tmp_path)
    source = (
        '<section><p style="left:100px;top:100px;width:300px;height:5px;font-size:40px">'
        "Title</p></section>"
    )
    saved = save_slide(deck, 0, source=source, version=read["version"], resource_root=tmp_path)
    assert any("height" in problem for problem in saved["problems"])
    assert slide_parts(deck, 0, tmp_path)["source"] == source


@pytest.mark.skipif(sys.platform != "win32", reason="Windows sharing rules")
def test_real_windows_sharing_violation_preserves_the_card(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    before = _snapshot(tmp_path)
    with deck.open("rb"), pytest.raises(PermissionError):
        _edit(deck)
    assert _snapshot(tmp_path) == before
    _edit(deck)
    assert "Edited" in slide_parts(deck, 0, tmp_path)["source"]


@pytest.mark.parametrize("damage", ["missing", "modified", "unbuilt"])
def test_undo_never_discards_an_unbuilt_page_or_restores_a_partial_snapshot(
    tmp_path: Path, damage: str
) -> None:
    from coscribe.tools.office.pptx import DeckChangedError

    deck = _deck(tmp_path, ("01.svg", _page()), ("02.svg", _page()))
    _edit(deck)
    pages = tmp_path / "pages"
    other = (pages if damage == "unbuilt" else pages / ".history/1") / "02.svg"
    if damage == "missing":
        other.unlink()
    else:
        other.write_text(_page().replace("第三季度汇报", "Changed"), encoding="utf-8")
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError if damage == "unbuilt" else SectionError):
        step_history(deck, -1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_template_card_keeps_the_panel_and_logo_through_edit_and_undo(tmp_path: Path) -> None:
    _template(tmp_path / "t.pptx")
    rect = '<rect id="own" x="80" y="200" width="100" height="50" fill="#123456"/>'
    deck = _build(tmp_path, _page('data-template-slide="1"', rect))
    original = (tmp_path / "pages/01.svg").read_bytes()

    def decorations() -> tuple[bytes, bytes, bytes]:
        slide = Presentation(deck).slides[0]
        panel, logo = slide.shapes[0], slide.shapes[1]
        assert [panel.name, logo.name] == ["panel", "logo"]
        return panel.element.xml.encode(), logo.element.xml.encode(), logo.image.blob

    before = decorations()
    page = slide_parts(deck, 0, tmp_path)
    assert len(page["parts"]) == 2
    assert page["underlay"].startswith("data:image/svg+xml;base64,")
    source = page["source"].replace("第三季度汇报", "Edited").replace("#123456", "#654321")
    save_slide(deck, 0, source=source, version=page["version"], resource_root=tmp_path)
    assert decorations() == before
    slide = Presentation(deck).slides[0]
    assert slide.shapes[2].text == "Edited"
    assert str(slide.shapes[3].fill.fore_color.rgb) == "654321"
    step_history(deck, -1, resource_root=tmp_path)
    assert decorations() == before
    assert (tmp_path / "pages/01.svg").read_bytes() == original


def test_template_card_refuses_a_rebound_or_changed_template(tmp_path: Path) -> None:
    _template(tmp_path / "t.pptx")
    deck = _build(tmp_path, _page('data-template-slide="1"'))
    page = slide_parts(deck, 0, tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        save_slide(
            deck,
            0,
            version=page["version"],
            resource_root=tmp_path,
            source=page["source"].replace('data-template-slide="1"', 'data-template-slide="2"'),
        )
    assert _snapshot(tmp_path) == before
    Presentation().save(tmp_path / "t.pptx")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        _edit(deck)
    assert _snapshot(tmp_path) == before


def test_saved_template_preview_does_not_cover_the_logo(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx import slide_svg

    _template(tmp_path / "t.pptx")
    deck = _build(tmp_path, _page('data-template-slide="1"'))
    _edit(deck)
    preview = slide_svg(deck, 0, tmp_path)
    assert 'fill="#1E2761"' in preview
    assert "data:image/png;base64," in preview
    assert '<rect width="100%" height="100%"' not in preview


def test_agent_rebuilds_converted_template_with_the_same_artwork(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine.tool import build_engine_tools

    _template(tmp_path / "t.pptx")
    deck = _build(tmp_path, _page('data-template-slide="1"'))
    _edit(deck)
    (tool,) = build_engine_tools(tmp_path)
    page = tmp_path / "pages/01.html"
    for template, title in (("t.pptx", "Revised"), ("", "Final")):
        page.write_text(
            page.read_text(encoding="utf-8").replace("Edited", title).replace("Revised", title),
            encoding="utf-8",
        )
        tool("pages", "deck.pptx", template=template)
        slide = Presentation(deck).slides[0]
        assert [s.name for s in slide.shapes] == ["panel", "logo", "title"]
        assert slide.shapes[2].text == title
    Presentation().save(tmp_path / "t.pptx")
    before = deck.read_bytes()
    with pytest.raises(SectionError):
        tool("pages", "deck.pptx", template="t.pptx")
    assert deck.read_bytes() == before


@pytest.mark.parametrize("index", [0, 1])
def test_save_identifies_the_broken_picture_without_exposing_its_path(
    tmp_path: Path, index: int
) -> None:
    import asyncio
    import json

    from coscribe.web.routes.slides import _run

    image = '<image href="assets/photo.png" width="190" height="150" x="400" y="320"/>'
    pages = [(f"{i}.svg", _page(body=image if index == i else "")) for i in range(2)]
    deck = _deck(tmp_path, *pages)
    photo = tmp_path / "pages/assets/photo.png"
    original = photo.read_bytes()
    photo.unlink()
    before = _snapshot(tmp_path)
    response = asyncio.run(_run(_edit, deck))
    assert response.status_code == 400
    assert _snapshot(tmp_path) == before
    assert json.loads(response.body) == {
        "reason": "slide_picture",
        "slide": index + 1,
        "error": f"Change not saved. Check the picture on slide {index + 1} and try again.",
    }
    photo.write_bytes(original)
    _edit(deck)
    assert "Edited" in slide_parts(deck, 0, tmp_path)["source"]
