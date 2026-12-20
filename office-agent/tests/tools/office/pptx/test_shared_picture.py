"""Only the requested picture reference may change, even with shared image parts."""

from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile, ZipInfo

import pytest
from coscribe_pptx import EditOperation, StaleRevision, edit_deck, inspect_deck
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from .helpers import _tools_by_name


@pytest.fixture
def deck(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("shutil.which", lambda name: None)
    original = tmp_path / "red.png"
    Image.new("RGB", (40, 20), "red").save(original)
    Image.new("RGB", (20, 40), "blue").save(tmp_path / "blue.jpg")
    prs = Presentation()
    for count in (2, 1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for i in range(count):
            pic = slide.shapes.add_picture(str(original), Inches(i * 3), 0, Inches(2), Inches(1))
            pic.name = "Logo"
            if count == 2 and i == 0:
                pic.crop_left = 0.125
                pic.rotation = 15
    path = tmp_path / "deck.pptx"
    prs.save(path)
    return path


def _app(deck: Path) -> Any:
    return _tools_by_name(deck.parent)["ReplaceImage"](
        path=deck.name, slide=1, shape_index=0, image_path="blue.jpg"
    )


def _copy(deck: Path) -> Any:
    data = deck.read_bytes()
    snap = inspect_deck(data, include_replacements=True)
    page = snap.slides[0]
    target = page.objects[0]
    assert "replace_picture" in target.actions
    op = EditOperation(
        page.id, "replace_picture", target.id, image=(deck.parent / "blue.jpg").read_bytes()
    )
    result = edit_deck(data, snap.revision, [op])
    with pytest.raises(StaleRevision):
        edit_deck(result.data, snap.revision, [op])
    return result


def test_both_writers_preserve_shared_pictures_and_frame(deck: Path) -> None:
    original = deck.read_bytes()
    result = _copy(deck)
    assert deck.read_bytes() == original
    app = _app(deck)
    assert result.receipt["requested"] == app["receipt"]["requested"] == ["slide 1 shape 2"]
    for data in [result.data, deck.read_bytes()]:
        first, second = Presentation(BytesIO(data)).slides
        target, other = first.shapes
        assert target.shape_id == 2 and target.name == "Logo"
        assert (target.left, target.top, target.width, target.height) == (0, 0, 1828800, 914400)
        assert (target.crop_left, target.rotation) == (0.125, 15)
        assert target.image.blob == (deck.parent / "blue.jpg").read_bytes()
        assert (
            other.image.blob
            == second.shapes[0].image.blob
            == (deck.parent / "red.png").read_bytes()
        )


def test_app_refuses_crop_damage_before_the_save_plan(
    deck: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pptx.parts.slide import SlidePart

    original = deck.read_bytes()
    attach = SlidePart.get_or_add_image_part

    def damaged(part: Any, image: Any) -> Any:
        part.slide.shapes[0].crop_left = 0.5
        return attach(part, image)

    monkeypatch.setattr(SlidePart, "get_or_add_image_part", damaged)
    with pytest.raises(ValueError, match="collateral"):
        _app(deck)
    assert deck.read_bytes() == original


@pytest.mark.parametrize("writer", [_app, _copy])
def test_shared_media_must_not_be_rewritten(
    deck: Path, monkeypatch: pytest.MonkeyPatch, writer: Any
) -> None:
    original = deck.read_bytes()
    write = ZipFile.writestr

    def corrupt(z: ZipFile, member: str | ZipInfo, data: bytes, *args: Any, **kw: Any) -> None:
        if (member.filename if isinstance(member, ZipInfo) else member) == "ppt/media/image1.png":
            data = (deck.parent / "blue.jpg").read_bytes()
        write(z, member, data, *args, **kw)

    monkeypatch.setattr(ZipFile, "writestr", corrupt)
    with pytest.raises(ValueError, match="collateral.*image1.png"):
        writer(deck)
    assert deck.read_bytes() == original


@pytest.mark.parametrize("kind", ["external", "svg", "dpi"])
def test_only_embedded_raster_references_are_offered(deck: Path, kind: str) -> None:
    from coscribe_pptx.xmlns import A14_NS
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls, qn

    prs = Presentation(deck)
    pic = prs.slides[0].shapes[0]
    blip = pic._element.blipFill.blip
    if kind == "external":
        blip.set(qn("r:link"), "rId99")
    else:
        payload = (
            '<asvg:svgBlip xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main"/>'
            if kind == "svg"
            else f'<a14:useLocalDpi xmlns:a14="{A14_NS}" val="0"/>'
        )
        blip.append(
            parse_xml(f'<a:extLst {nsdecls("a")}><a:ext uri="x">{payload}</a:ext></a:extLst>')
        )
    prs.save(deck)
    original = deck.read_bytes()
    obj = inspect_deck(original, include_replacements=True).slides[0].objects[0]
    assert ("replace_picture" in obj.actions) == (kind == "dpi")
    if kind != "dpi":
        with pytest.raises(ValueError, match="embedded picture"):
            _app(deck)
        assert deck.read_bytes() == original
