"""A local image is an input to a generated slide even when the page text never changes."""

from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from coscribe_pptx import compiler
from PIL import Image
from pptx import Presentation

from coscribe.tools.office.pptx import (
    SectionError,
    add_comment,
    add_slide_asset,
    delete_slide,
    move_slide,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_engine_template import _page

_PICTURE = '<image href="assets/photo.png" width="190" height="150" x="400" y="320"/>'
_BLUE = (30, 120, 200)
_RED = (210, 40, 70)


def _colours(deck: Path) -> list[tuple[int, int, int]]:
    return [
        Image.open(io.BytesIO(shape.image.blob)).convert("RGB").getpixel((0, 0))
        for slide in Presentation(str(deck)).slides
        for shape in slide.shapes
        if hasattr(shape, "image")
    ]


def _photo_deck(root: Path) -> Path:
    return _deck(root, ("01-title.svg", _page()), ("02-photo.svg", _page(body=_PICTURE)))


def _edit_title(deck: Path, index: int = 0) -> None:
    slide = slide_parts(deck, index, deck.parent)
    source = slide["source"].replace("第三季度汇报", "Edited")
    save_slide(deck, index, source=source, version=slide["version"], resource_root=deck.parent)


@pytest.mark.parametrize(
    "operation", ["edit", "move", "undo", "redo", "restore_deleted", "section"]
)
def test_a_same_name_substitution_cannot_change_another_page(
    tmp_path: Path, operation: str
) -> None:
    deck = _photo_deck(tmp_path)
    photo = tmp_path / "pages/assets/photo.png"
    original = photo.read_bytes()
    add_comment(
        deck, slide="01-title", text="Keep", author="A", x=0.4, y=0.5, element="", sent=False
    )
    if operation in ("undo", "redo"):
        _edit_title(deck)
    if operation == "redo":
        step_history(deck, -1, resource_root=tmp_path)
    if operation == "section":
        _edit_title(deck, 1)
        assert (photo.parents[1] / "02-photo.html").is_file()
    assert _colours(deck) == [_BLUE]
    if operation == "restore_deleted":
        delete_slide(deck, 1, resource_root=tmp_path)
        assert not _colours(deck)

    def act() -> None:
        if operation in ("restore_deleted", "undo", "redo"):
            step_history(deck, 1 if operation == "redo" else -1, resource_root=tmp_path)
        elif operation == "move":
            move_slide(deck, 1, 0, resource_root=tmp_path)
        else:
            _edit_title(deck)

    Image.new("RGB", (96, 44), _RED).save(photo)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError) as caught:
        act()
    assert "picture" in (caught.value.user_message or "").lower()
    assert _snapshot(tmp_path) == before
    photo.write_bytes(original)
    act()
    assert _colours(deck) == [_BLUE]


def test_an_explicit_build_can_adopt_new_bytes_and_undo_checks_its_own_input(
    tmp_path: Path,
) -> None:
    deck = _photo_deck(tmp_path)
    photo = tmp_path / "pages/assets/photo.png"
    blue = photo.read_bytes()
    Image.new("RGB", (96, 44), _RED).save(photo)
    red = photo.read_bytes()
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _colours(deck) == [_RED]
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        step_history(deck, -1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before
    photo.write_bytes(blue)
    step_history(deck, -1, resource_root=tmp_path)
    assert _colours(deck) == [_BLUE]
    photo.write_bytes(red)
    step_history(deck, 1, resource_root=tmp_path)
    assert _colours(deck) == [_RED]


def test_unreferenced_files_and_new_picture_insertion_do_not_invalidate_an_edit(
    tmp_path: Path,
) -> None:
    deck = _photo_deck(tmp_path)
    contents = io.BytesIO()
    Image.new("RGB", (96, 44), _RED).save(contents, "PNG")
    slide = slide_parts(deck, 0, tmp_path)
    upload = add_slide_asset(
        deck, "photo.png", contents.getvalue(), index=0, version=slide["version"]
    )
    source = slide["source"].replace(
        "</section>",
        f'<img src="{upload["src"]}" '
        'style="left:100px;top:320px;width:96px;height:44px"/></section>',
    )
    save_slide(deck, 0, source=source, version=slide["version"], resource_root=tmp_path)
    assert _colours(deck) == [_RED, _BLUE]
    step_history(deck, -1, resource_root=tmp_path)
    assert _colours(deck) == [_BLUE]
    step_history(deck, 1, resource_root=tmp_path)
    assert _colours(deck) == [_RED, _BLUE]


def test_another_upload_can_claim_the_next_name_before_create(tmp_path: Path) -> None:
    deck = _photo_deck(tmp_path)
    assets = tmp_path / "pages/assets"
    blue = (assets / "photo.png").read_bytes()
    red = io.BytesIO()
    Image.new("RGB", (96, 44), _RED).save(red, "PNG")
    claimed = assets / "photo-2.png"
    original_open = Path.open

    def claim_first(path: Path, *args: Any, **kwargs: Any) -> Any:
        # The other request completes after name selection but before creation.
        if path == claimed and not claimed.exists():
            with original_open(path, "xb") as file:
                file.write(blue)
        return original_open(path, *args, **kwargs)

    version = slide_parts(deck, 0, tmp_path)["version"]
    with patch.object(Path, "open", claim_first):
        uploaded = add_slide_asset(deck, "photo.png", red.getvalue(), index=0, version=version)
    assert claimed.read_bytes() == blue
    assert uploaded["src"] == "assets/photo-3.png"
    assert (assets / "photo-3.png").read_bytes() == red.getvalue()


def _legacy_receipt(root: Path) -> None:
    folder = root / "pages"
    path = folder / "build.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest.pop("pictures", None)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    # Earlier releases signed just the page names, page bytes and any comments.
    digest = hashlib.sha256()
    for page in sorted(folder.glob("*.svg")):
        digest.update(page.name.encode() + b"\0" + page.read_bytes() + b"\0")
    log = folder / ".history/states.json"
    state = {"dir": "1", "by": "coscribe", "digest": digest.hexdigest()}
    log.write_text(json.dumps({"states": [state], "at": 0}), encoding="utf-8")


def test_embedded_data_and_text_do_not_need_a_picture_receipt(tmp_path: Path) -> None:
    data = io.BytesIO()
    Image.new("RGB", (96, 44), _BLUE).save(data, "PNG")
    uri = "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()
    deck = _deck(
        tmp_path,
        ("01.svg", _page()),
        ("02.svg", _page(body=_PICTURE.replace("assets/photo.png", uri))),
    )
    _legacy_receipt(tmp_path)
    (tmp_path / "pages/assets/photo.png").unlink()
    _edit_title(deck)
    assert _colours(deck) == [_BLUE]


def test_old_photo_deck_allows_card_edit_only_with_original_picture(tmp_path: Path) -> None:
    deck = _photo_deck(tmp_path)
    _legacy_receipt(tmp_path)
    path = tmp_path / "pages/build.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest.pop("package")
    manifest.pop("archive")
    path.write_text(json.dumps(manifest), encoding="utf-8")

    photo = tmp_path / "pages/assets/photo.png"
    original = photo.read_bytes()
    Image.new("RGB", (96, 44), _RED).save(photo)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        _edit_title(deck)
    assert _snapshot(tmp_path) == before

    photo.write_bytes(original)
    _edit_title(deck)
    assert "Edited" in slide_parts(deck, 0, tmp_path)["source"]
    assert _colours(deck) == [_BLUE]


def test_a_linked_image_on_a_legacy_build_needs_explicit_verification(tmp_path: Path) -> None:
    deck = _photo_deck(tmp_path)
    _legacy_receipt(tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError) as caught:
        _edit_title(deck)
    assert "rebuild" in (caught.value.user_message or "").lower()
    assert _snapshot(tmp_path) == before
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    _edit_title(deck)
    assert _colours(deck) == [_BLUE]


def test_a_change_after_conversion_cannot_be_recorded_as_the_embedded_image(tmp_path: Path) -> None:
    photo = tmp_path / "pages/assets/photo.png"
    attach = compiler.attach_relationships

    def change(slide: Any, ctx: Any, shapes: list[str], report: compiler.PageReport) -> list[str]:
        if report.name == "02-photo.svg":
            Image.new("RGB", (96, 44), _RED).save(photo)
        return attach(slide, ctx, shapes, report)

    with patch.object(compiler, "attach_relationships", side_effect=change):
        deck = _photo_deck(tmp_path)
    assert _colours(deck) == [_BLUE]
    with Image.open(photo) as image:
        assert image.getpixel((0, 0)) == _RED
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        _edit_title(deck)
    assert _snapshot(tmp_path) == before


def test_a_changed_history_receipt_cannot_authorize_another_image(tmp_path: Path) -> None:
    deck = _photo_deck(tmp_path)
    _edit_title(deck)
    log = tmp_path / "pages/.history/states.json"
    record = json.loads(log.read_text(encoding="utf-8"))
    record["states"][0]["pictures"] = {}
    log.write_text(json.dumps(record), encoding="utf-8")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        step_history(deck, -1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_first_paste_is_allowed_on_a_legacy_text_only_deck(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _page()))
    _legacy_receipt(tmp_path)
    slide = slide_parts(deck, 0, tmp_path)
    image = '<img src="assets/photo.png" style="left:100px;top:320px;width:96px;height:44px"/>'
    source = slide["source"].replace("</section>", image + "</section>")
    save_slide(deck, 0, source=source, version=slide["version"], resource_root=tmp_path)
    assert _colours(deck) == [_BLUE]
    step_history(deck, -1, resource_root=tmp_path)
    assert not _colours(deck)
    step_history(deck, 1, resource_root=tmp_path)
    assert _colours(deck) == [_BLUE]


def test_two_reads_of_one_reference_must_agree_in_nested_groups(tmp_path: Path) -> None:
    linked = _PICTURE.replace("href=", "xlink:href=")
    nested = _page('xmlns:xlink="http://www.w3.org/1999/xlink"', f"<g><g>{linked}</g></g>")
    deck = _deck(tmp_path, ("01-one.svg", nested), ("02-two.svg", _page(body=_PICTURE)))
    photo = tmp_path / "pages/assets/photo.png"
    blue = photo.read_bytes()
    attach = compiler.attach_relationships

    def change(slide: Any, ctx: Any, shapes: list[str], report: compiler.PageReport) -> list[str]:
        if report.name == "01-two.svg":
            Image.new("RGB", (96, 44), _RED).save(photo)
        else:
            photo.write_bytes(blue)
        return attach(slide, ctx, shapes, report)

    before = _snapshot(tmp_path)
    with patch.object(compiler, "attach_relationships", side_effect=change):
        with pytest.raises(SectionError):
            move_slide(deck, 1, 0, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before
    move_slide(deck, 1, 0, resource_root=tmp_path)
    assert _colours(deck) == [_BLUE, _BLUE]


def test_agent_insert_uses_panel_asset_and_undo_restores_deleted_picture(tmp_path: Path) -> None:
    from .tools.office.pptx.helpers import _tools_by_name

    deck = _photo_deck(tmp_path)
    image = tmp_path / "red.png"
    Image.new("RGB", (96, 44), _RED).save(image)
    read = slide_parts(deck, 0, tmp_path)
    panel = add_slide_asset(deck, "card.png", image.read_bytes(), index=0, version=read["version"])
    result = _tools_by_name(tmp_path)["AddSlideImage"](
        path=deck.name, slide=1, image_path=image.name, left=1, top=2, width=3
    )
    assert result["asset"] == {**panel, "src": "assets/red.png"}
    assert result["receipt"]["requested"] == ["ppt/slides/slide1.xml"]
    assert result["receipt"]["collateral"] == []
    assert "ppt/slides/_rels/slide2.xml.rels" in result["receipt"]["allowed_consequences"]
    [picture] = [s for s in Presentation(deck).slides[0].shapes if hasattr(s, "image")]
    assert (picture.left.inches, picture.top.inches, picture.width.inches) == (1, 2, 3)
    assert picture.height.inches == pytest.approx(3 * 44 / 96, abs=0.01)
    inserted = slide_parts(deck, 0, tmp_path)
    assert "assets/red.png" in inserted["source"] and _colours(deck) == [_RED, _BLUE]
    save_slide(deck, 0, source=read["source"], version=inserted["version"], resource_root=tmp_path)
    assert _colours(deck) == [_BLUE]
    image.unlink()
    step_history(deck, -1, resource_root=tmp_path)
    assert _colours(deck) == [_RED, _BLUE]


@pytest.mark.parametrize("kind", ["BMP", "TIFF"])
@pytest.mark.parametrize("generated", [False, True])
def test_agent_can_still_insert_legacy_rasters(tmp_path: Path, kind: str, generated: bool) -> None:
    from .tools.office.pptx.helpers import _tools_by_name

    if generated:
        deck = _photo_deck(tmp_path)
    else:
        deck = tmp_path / "imported.pptx"
        prs = Presentation()
        prs.slides.add_slide(prs.slide_layouts[6])
        prs.save(deck)
    image = tmp_path / f"photo.{kind.lower()}"
    Image.new("RGB", (96, 44), _RED).save(image)
    result = _tools_by_name(tmp_path)["AddSlideImage"](
        path=deck.name, slide=1, image_path=image.name
    )
    [picture] = [s for s in Presentation(deck).slides[0].shapes if hasattr(s, "image")]
    assert _colours(deck)[0] == _RED
    if generated:
        src = result["asset"]["src"]
        assert src.endswith(".png") and src in slide_parts(deck, 0, tmp_path)["source"]
        stored = (tmp_path / "pages" / src).read_bytes()
        assert result["asset"]["sha256"] == hashlib.sha256(stored).hexdigest()
    else:
        assert picture.image.blob == image.read_bytes()
        assert result["asset"]["format"] == kind


def test_agent_stretches_a_picture_when_both_dimensions_are_explicit(tmp_path: Path) -> None:
    from .tools.office.pptx.helpers import _tools_by_name

    deck = _photo_deck(tmp_path)
    _tools_by_name(tmp_path)["AddSlideImage"](
        path=deck.name, slide=1, image_path="pages/assets/photo.png", width=2, height=2
    )
    [picture] = [s for s in Presentation(deck).slides[0].shapes if hasattr(s, "image")]
    assert picture.width.inches == picture.height.inches == 2
    assert picture.crop_left == picture.crop_right == picture.crop_top == picture.crop_bottom == 0
    assert "object-fit:fill" in slide_parts(deck, 0, tmp_path)["source"]


def test_agent_adds_a_picture_to_a_self_closing_section(tmp_path: Path) -> None:
    from .tools.office.pptx.helpers import _tools_by_name

    deck = _deck(tmp_path, ("01.html", '<section style="background:#123456"/>'))
    _tools_by_name(tmp_path)["AddSlideImage"](
        path=deck.name, slide=1, image_path="pages/assets/photo.png"
    )
    assert _colours(deck) == [_BLUE]
    assert "background:#123456" in slide_parts(deck, 0, tmp_path)["source"]


def test_agent_insert_renumbers_a_jpeg_after_a_new_png(tmp_path: Path) -> None:
    from .tools.office.pptx.helpers import _tools_by_name

    photo = tmp_path / "pages/assets/photo.jpg"
    photo.parent.mkdir(parents=True)
    Image.new("RGB", (96, 44), _BLUE).save(photo)
    deck = _deck(
        tmp_path,
        ("01-title.svg", _page()),
        ("02-photo.svg", _page(body=_PICTURE.replace("photo.png", "photo.jpg"))),
    )
    with ZipFile(deck) as package:
        jpeg = package.read("ppt/media/image1.jpg")
    Image.new("RGB", (96, 44), _RED).save(tmp_path / "red.png")
    result = _tools_by_name(tmp_path)["AddSlideImage"](
        path=deck.name, slide=1, image_path="red.png"
    )

    assert "ppt/media/image1.jpg" in result["receipt"]["allowed_consequences"]
    assert result["receipt"]["collateral"] == []
    with ZipFile(deck) as package:
        assert "ppt/media/image1.jpg" not in package.namelist()
        assert package.read("ppt/media/image2.jpg") == jpeg
    first, second = Presentation(deck).slides
    assert first.shapes[-1].image.ext == "png"
    assert second.shapes[-1].image.blob == jpeg


def test_agent_insert_refuses_a_change_to_a_sibling_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .tools.office.pptx.helpers import _tools_by_name
    from .tools.office.pptx.test_verified_edits import _change_member

    deck = _photo_deck(tmp_path)
    image = tmp_path / "red.png"
    Image.new("RGB", (96, 44), _RED).save(image)
    before = deck.read_bytes()
    source = slide_parts(deck, 0, tmp_path)
    _change_member(monkeypatch, "ppt/slides/slide2.xml", "第三季度汇报".encode(), b"Lost")
    with pytest.raises(ValueError, match="collateral"):
        _tools_by_name(tmp_path)["AddSlideImage"](path=deck.name, slide=1, image_path=image.name)
    assert deck.read_bytes() == before
    assert slide_parts(deck, 0, tmp_path) == source
