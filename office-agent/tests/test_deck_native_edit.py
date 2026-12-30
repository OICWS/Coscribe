"""Card edits to a deck with no page sources preserve the uploaded package."""

import hashlib
import io
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Inches, Pt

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


def test_native_title_style_follows_the_master_layout_and_local_run(tmp_path: Path) -> None:
    deck = tmp_path / "title.pptx"
    prs = Presentation()
    layout = prs.slide_layouts[5]
    layout.placeholders[0].text_frame.margin_left = Pt(27)
    layout.placeholders[0].text_frame.word_wrap = False
    title = prs.slides.add_slide(layout).shapes.title
    title.text = "Quarterly results"
    title.text_frame.margin_top = Pt(20)
    override = prs.slides.add_slide(layout).shapes.title
    override.text = "Annual results"
    override.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    override.text_frame.word_wrap = True
    paragraph = override.text_frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.RIGHT
    paragraph.font.size = Pt(35)
    run = paragraph.runs[0]
    run.font.size = Pt(32)
    run.font.name = "Georgia"
    run.font.bold = True
    run.font.italic = True
    prs.save(str(deck))
    before = deck.read_bytes()
    card = _read(deck)
    assert card["heightPt"] == 540
    first, second = (slide["objects"][0]["textStyle"] for slide in card["slides"])
    assert (first["fontSizePt"], first["fontFamily"]) == (44, "Calibri")
    assert (first["align"], first["anchor"]) == ("center", "middle")
    assert first["insetsPt"] == [20, 7.2, 3.6, 27]
    assert (second["fontSizePt"], second["fontFamily"]) == (32, "Georgia")
    assert (second["align"], second["anchor"]) == ("right", "bottom")
    assert second["insetsPt"] == [3.6, 7.2, 3.6, 27]
    assert second["bold"] and second["italic"]
    assert not first["wrap"] and second["wrap"]
    assert deck.read_bytes() == before


def test_native_title_autofit_is_local_to_its_layout(tmp_path: Path) -> None:
    deck = tmp_path / "titles.pptx"
    prs = Presentation()
    layout = prs.slide_layouts[0]
    layout.placeholders[0].text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
    layout.placeholders[0].element.xpath(".//a:normAutofit")[0].set("fontScale", "75000")
    for _ in range(2):
        title = prs.slides.add_slide(layout).shapes.title
        title.text = "Sales"
    title.text_frame.auto_size = MSO_AUTO_SIZE.NONE
    malformed = prs.slides.add_slide(prs.slide_layouts[5]).shapes.title
    malformed.text = "Draft"
    malformed.text_frame.paragraphs[0].runs[0].font.size = Pt(24)
    malformed.element.xpath(".//a:rPr")[0].set("sz", "bad")
    prs.save(str(deck))
    first, second, third = (s["objects"][0] for s in _read(deck)["slides"])
    assert first["textStyle"]["fontSizePt"] == 33
    assert first["textStyle"]["wrap"]
    assert second["textStyle"]["fontSizePt"] == 44
    assert third["text"] == "Draft" and third["textStyle"] is None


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


@pytest.mark.parametrize("step", ["undo", "redo"])
def test_same_native_fill_preserves_history(tmp_path: Path, step: str) -> None:
    deck = _deck(tmp_path)
    _edit(deck, "fill", "#2868D7")
    before = deck.read_bytes()
    _edit(deck, "text", "After")
    after = deck.read_bytes()
    if step == "redo":
        _edit(deck, "undo")
    original, expected = (after, before) if step == "undo" else (before, after)
    result = _edit(deck, "fill", "#2868D7")
    assert result["version"] == hashlib.sha256(original).hexdigest()
    assert not any(result["receipt"].values())
    assert deck.read_bytes() == original
    assert result[step] and _read(deck)[step]
    _edit(deck, step)
    assert deck.read_bytes() == expected
    if step == "undo":
        assert _read(deck)["redo"]
        assert not _edit(deck, "fill", "#1199DD")["redo"]


def test_same_native_fill_refuses_an_external_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine import native_edit

    deck = _deck(tmp_path)
    replacement = deck.read_bytes()
    _edit(deck, "fill", "#2868D7")
    verify = native_edit.edit_deck

    def change_after_verification(*args):
        result = verify(*args)
        assert not result.changed_members
        deck.write_bytes(replacement)
        return result

    monkeypatch.setattr(native_edit, "edit_deck", change_after_verification)
    with pytest.raises(SlideChanged):
        _edit(deck, "fill", "#2868D7")
    assert deck.read_bytes() == replacement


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


@pytest.mark.parametrize("wide", [False, True])
def test_imported_card_and_standalone_inspection_agree(tmp_path: Path, wide: bool) -> None:
    from coscribe_pptx import inspect_deck

    deck = _deck(tmp_path, wide)
    prs = Presentation(str(deck))
    slide = prs.slides[1]
    slide.shapes[0].text_frame.paragraphs[0].add_run().text = " more"
    slide.shapes.add_table(1, 1, 0, 0, Inches(1), Inches(1))
    ids = prs._element.sldIdLst
    ids.insert(0, ids[1])
    prs.save(str(deck))
    original = deck.read_bytes()
    modified = deck.stat().st_mtime_ns
    snapshot = inspect_deck(original)
    card = _read(deck)
    assert card["version"] == snapshot.revision == hashlib.sha256(original).hexdigest()
    assert (snapshot.width_emu, snapshot.height_emu) == (prs.slide_width, prs.slide_height)
    assert [s.id for s in snapshot.slides] == [257, 256]
    assert [s["id"] for s in card["slides"]] == [257, 256]
    for native, page in zip(card["slides"], snapshot.slides, strict=True):
        for item, shape in zip(native["objects"], page.objects, strict=True):
            assert (item["id"], item["name"], item.get("text")) == (
                shape.id,
                shape.name,
                shape.text,
            )
            assert item["actions"] == list(shape.actions)
    assert "text" in snapshot.slides[0].objects[0].refusals
    multi, table = card["slides"][0]["objects"]
    assert "multiple text runs" in multi["textRefusal"]
    assert "text" not in multi and "text" not in multi["actions"]
    assert "textStyle" not in multi and "textStyle" not in table
    assert "textRefusal" not in table
    assert "textRefusal" not in card["slides"][1]["objects"][0]
    assert snapshot.slides[0].objects[1].actions == ("move",)
    assert snapshot.slides[1].objects[0].actions == (
        "text",
        "fill",
        "delete",
        "move",
        "resize",
        "format",
    )
    assert deck.read_bytes() == original and deck.stat().st_mtime_ns == modified


@pytest.mark.parametrize("duplicate", ["shape", "slide"])
def test_ambiguous_native_ids_cannot_target_an_edit(tmp_path: Path, duplicate: str) -> None:
    from coscribe_pptx import inspect_deck

    deck = _deck(tmp_path)
    prs = Presentation(str(deck))
    if duplicate == "slide":
        ids = prs._element.sldIdLst
        ids[1].set("id", str(ids[0].id))
    else:
        slide = prs.slides[0]
        copy = slide.shapes.add_textbox(0, 0, Inches(1), Inches(1))
        copy._element.xpath(".//p:cNvPr")[0].set("id", "2")
    prs.save(str(deck))
    data = deck.read_bytes()
    snapshot = inspect_deck(data)
    if duplicate == "slide":
        assert (
            snapshot.reason and capabilities(deck, "thread", Presentation(str(deck)), data) is None
        )
    else:
        assert all(not obj.actions for obj in snapshot.slides[0].objects)
        assert all(not obj["actions"] for obj in _read(deck)["slides"][0]["objects"])
    with pytest.raises((SlideChanged, ValueError)):
        ImportedSlides.edit(deck, "thread", snapshot.revision, 256, 2, "delete")
    assert deck.read_bytes() == data


def test_package_batch_preserves_every_untouched_member(tmp_path: Path) -> None:
    from coscribe_pptx import EditOperation, edit_deck, inspect_deck

    path = _deck(tmp_path)
    before = path.read_bytes()
    snapshot = inspect_deck(before)
    sid = snapshot.slides[0].id
    image = io.BytesIO()
    Image.new("RGB", (30, 20), "red").save(image, "PNG")
    picture = EditOperation(sid, "picture", image=image.getvalue())
    result = edit_deck(
        before,
        snapshot.revision,
        [
            EditOperation(sid, "text", 2, "New"),
            EditOperation(sid, "fill", 2, "#00AAFF"),
            picture,
            picture,
        ],
    )
    assert path.read_bytes() == before
    assert result.revision == hashlib.sha256(result.data).hexdigest()
    assert result.affected == ((sid, 2), (sid, 3), (sid, 4))
    with ZipFile(io.BytesIO(before)) as old, ZipFile(io.BytesIO(result.data)) as new:
        added = set(new.namelist()) - set(old.namelist())
        assert len(added) == 2 and all(name.startswith("ppt/media/") for name in added)
        touched = {
            "ppt/slides/slide1.xml",
            "ppt/slides/_rels/slide1.xml.rels",
            "[Content_Types].xml",
        }
        assert set(result.changed_members) == added | touched
        assert result.receipt["requested"] == [
            "fill slide 1 shape 2",
            "slide 1 shape 3",
            "slide 1 shape 4",
            "text slide 1 shape 2",
        ]
        assert set(result.receipt["allowed_consequences"]) == (added | touched) - {
            "ppt/slides/slide1.xml"
        }
        for name in set(old.namelist()) - touched:
            assert old.read(name) == new.read(name)
    shapes = Presentation(io.BytesIO(result.data)).slides[0].shapes
    assert shapes[0].text == "New" and str(shapes[0].fill.fore_color.rgb) == "00AAFF"
    assert shapes[1].image.blob == shapes[2].image.blob == image.getvalue()


def test_package_rejects_stale_or_invalid_batch(tmp_path: Path) -> None:
    from coscribe_pptx import EditOperation, StaleRevision, edit_deck, inspect_deck

    path = _deck(tmp_path)
    data = path.read_bytes()
    base = inspect_deck(data)
    sid = base.slides[0].id
    edit = EditOperation(sid, "text", 2, "New")
    with pytest.raises(StaleRevision):
        edit_deck(data, "wrong", [edit])
    for bad in (
        EditOperation(sid, "delete", 999),
        EditOperation(sid, "fill", 2, "bad"),
        EditOperation(sid, "picture", image=b"bad"),
        EditOperation(sid, "unknown", 2),
    ):
        with pytest.raises(ValueError):
            edit_deck(data, base.revision, [edit, bad])
    with pytest.raises(ValueError):
        edit_deck(data, base.revision, [EditOperation(sid, "delete", 2), edit])
    assert path.read_bytes() == data


def test_imported_card_rejects_mixed_text_and_picture_payload(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    before = deck.read_bytes()
    with pytest.raises(ValueError, match="unsupported object"):
        _edit(deck, "text", "After", image=b"unexpected")
    assert deck.read_bytes() == before
    assert not _read(deck)["undo"]
