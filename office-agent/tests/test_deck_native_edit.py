"""Card edits to a deck with no page sources preserve the uploaded package."""

import io
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Inches

from coscribe.tools import ImportedSlides, SlideChanged, _file_locks
from coscribe.tools.office.pptx.engine.native_edit import capabilities


def _deck(folder: Path, wide: bool = False) -> Path:
    deck = folder / "import.pptx"
    prs = Presentation()
    if wide:
        prs.slide_width = Inches(13.333)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(3), Inches(1))
    shape.text = "Before"
    slide.notes_slide.notes_text_frame.text = "Keep these notes"
    other = prs.slides.add_slide(prs.slide_layouts[6])
    other.shapes.add_textbox(0, 0, Inches(2), Inches(1)).text = "Unrelated"
    prs.save(str(deck))
    with ZipFile(deck, "a") as package:
        package.writestr("custom/vendor.xml", b"<vendor/>")
    return deck


def _read(deck: Path, owner: str = "thread") -> dict:
    details = capabilities(deck, owner, Presentation(str(deck)), deck.read_bytes())
    assert details
    return details


def _edit(deck: Path, action: str, value: str = "", image: bytes = b"") -> dict:
    read = _read(deck)
    slide = read["slides"][0]
    return ImportedSlides.edit(
        deck, "thread", read["version"], slide["id"], 2, action, value, image
    )


@pytest.mark.parametrize("wide", [False, True])
def test_native_edit_keeps_unrelated_parts_and_undo_is_exact(tmp_path: Path, wide: bool) -> None:
    deck = _deck(tmp_path, wide)
    before = deck.read_bytes()
    assert _edit(deck, "text", "After")["undo"]
    assert Presentation(str(deck)).slides[0].shapes[0].text == "After"
    with ZipFile(io.BytesIO(before)) as old, ZipFile(deck) as new:
        assert set(old.namelist()) == set(new.namelist())
        assert [n for n in old.namelist() if new.read(n) != old.read(n)] == [
            "ppt/slides/slide1.xml"
        ]
    assert not _read(deck, "other")["undo"]
    changed = deck.read_bytes()
    _edit(deck, "undo")
    assert deck.read_bytes() == before
    _edit(deck, "redo")
    assert deck.read_bytes() == changed
    _edit(deck, "fill", "#1199DD")
    assert str(Presentation(str(deck)).slides[0].shapes[0].fill.fore_color.rgb) == "1199DD"
    _edit(deck, "delete")
    assert len(Presentation(str(deck)).slides[0].shapes) == 0
    _edit(deck, "undo")
    _edit(deck, "text", "New branch")
    assert not _read(deck)["redo"]


def test_native_picture_has_a_relationship_and_is_reversible(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    before = deck.read_bytes()
    png = io.BytesIO()
    Image.new("RGB", (120, 90), "blue").save(png, "PNG")
    _edit(deck, "picture", image=png.getvalue())
    slide = Presentation(str(deck)).slides[0]
    assert slide.shapes[1].image.blob == png.getvalue()
    assert slide.notes_slide.notes_text_frame.text == "Keep these notes"
    _edit(deck, "undo")
    assert deck.read_bytes() == before


def test_stale_native_writes_and_failed_replacement_do_not_advance_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = _deck(tmp_path)
    read = _read(deck)
    _edit(deck, "text", "External")
    current = deck.read_bytes()
    with pytest.raises(SlideChanged):
        ImportedSlides.edit(deck, "thread", read["version"], 256, 2, "delete")

    def locked(source: Path, target: Path) -> None:
        raise PermissionError(target)

    monkeypatch.setattr(_file_locks, "replace_with_retry", locked)
    with pytest.raises(PermissionError):
        _edit(deck, "undo")
    assert deck.read_bytes() == current
    assert _read(deck)["undo"] and not _read(deck)["redo"]


def test_connected_shapes_and_rich_text_refuse_destructive_edits(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    prs = Presentation(str(deck))
    slide = prs.slides[0]
    slide.shapes[0].text_frame.paragraphs[0].add_run().text = "second"
    edge = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 200, 200)
    edge.begin_connect(slide.shapes[0], 1)
    prs.save(str(deck))
    before = deck.read_bytes()
    for action in ["delete", "text", "unsupported"]:
        with pytest.raises(ValueError):
            _edit(deck, action, "Lost")
    assert deck.read_bytes() == before


def test_native_edit_follows_slide_id_after_reordering(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    prs = Presentation(str(deck))
    ids = prs._element.sldIdLst
    ids.insert(0, ids[1])
    prs.save(str(deck))
    _edit(deck, "text", "First now")
    slides = Presentation(str(deck)).slides
    assert [slide.shapes[0].text for slide in slides] == ["First now", "Before"]


def test_protected_package_stays_read_only(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    read = _read(deck)
    with ZipFile(deck, "a") as package:
        package.writestr("_xmlsignatures/sig1.xml", b"<signature/>")
    before = deck.read_bytes()
    assert capabilities(deck, "thread", Presentation(str(deck)), before) is None
    with pytest.raises(SlideChanged):
        ImportedSlides.edit(deck, "thread", read["version"], 256, 2, "delete")
    assert deck.read_bytes() == before


def test_hidden_pages_do_not_offer_an_edit_against_another_preview(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    assert _read(deck)["ratio"] == pytest.approx(4 / 3)
    prs = Presentation(str(deck))
    prs.slides[0]._element.set("show", "0")
    prs.save(str(deck))
    assert capabilities(deck, "thread", Presentation(str(deck)), deck.read_bytes()) is None
