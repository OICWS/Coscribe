"""A photo whose camera noted which way up it is goes into a deck, a Word file and a measurement
the way the person sees it."""

import re
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from coscribe_ooxml import upright_picture
from coscribe_pptx import EditOperation, edit_deck, inspect_deck
from docx import Document
from PIL import Image, ImageDraw
from pptx import Presentation

from coscribe.tools.office.pptx.picture_measure import measure_picture
from coscribe.tools.presentations import build_presentation_tools
from tests.test_documents_tool import _tools_by_name as word_tools


def _photo(kind: str = "JPEG", orientation: int | None = 6, mode: str = "RGB") -> bytes:
    """Stored lying, 360x120, red left and blue right; upright it is 120x360 with red on top."""
    image = Image.new("RGB", (360, 120), "blue")
    image.paste("red", (0, 0, 180, 120))
    exif = Image.Exif()
    if orientation:
        exif[274] = orientation
    out = BytesIO()
    image.convert(mode).save(out, kind, exif=exif)
    return out.getvalue()


def _is_upright(data: bytes) -> bool:
    with Image.open(BytesIO(data)) as image:
        seen = image.convert("RGB")
        top, bottom = seen.getpixel((60, 40)), seen.getpixel((60, 300))
        return (
            image.size == (120, 360)
            and image.getexif().get(274) in (None, 1)
            and top[0] > 200 > bottom[0]
            and bottom[2] > 200 > top[2]
        )


@pytest.fixture
def tools(tmp_path: Path) -> dict[str, Any]:
    (tmp_path / "photo.jpg").write_bytes(_photo())
    found = {tool.__name__: tool for tool in build_presentation_tools(tmp_path)}
    found["WritePresentation"](path="deck.pptx", content="# One\n- text")
    return found


def _pictures(path: Path) -> list[Any]:
    return [s for s in Presentation(path).slides[0].shapes if hasattr(s, "image")]


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP", "TIFF"])
def test_the_pixels_are_turned(kind: str) -> None:
    assert _is_upright(upright_picture(_photo(kind)))


def test_a_cmyk_photo_keeps_its_colours() -> None:
    assert _is_upright(upright_picture(_photo(mode="CMYK")))


@pytest.mark.parametrize("data", [_photo(orientation=None), _photo(orientation=1), b"no picture"])
def test_anything_else_keeps_its_bytes(data: bytes) -> None:
    assert upright_picture(data) == data


def test_a_large_photo_does_not_grow_much() -> None:
    noise = Image.effect_noise((1400, 1000), 60).convert("RGB")
    exif = Image.Exif()
    exif[274] = 6
    out = BytesIO()
    noise.save(out, "JPEG", exif=exif, quality=80)
    assert len(upright_picture(out.getvalue())) < 1.5 * len(out.getvalue())


def test_a_photo_added_to_a_slide_stands_upright(tmp_path: Path, tools: dict[str, Any]) -> None:
    result = tools["AddSlideImage"](path="deck.pptx", slide=1, image_path="photo.jpg")
    (picture,) = _pictures(tmp_path / "deck.pptx")
    assert picture.height == pytest.approx(3 * picture.width, rel=0.01)
    assert _is_upright(picture.image.blob)
    assert (result["asset"]["width"], result["asset"]["height"]) == (120, 360)
    assert (tmp_path / "photo.jpg").read_bytes() == _photo()


def test_a_replaced_picture_stands_upright(tmp_path: Path, tools: dict[str, Any]) -> None:
    Image.new("RGB", (20, 60), "green").save(tmp_path / "old.png")
    tools["AddSlideImage"](path="deck.pptx", slide=1, image_path="old.png")
    (old,) = _pictures(tmp_path / "deck.pptx")
    index = list(Presentation(tmp_path / "deck.pptx").slides[0].shapes)
    position = [shape.shape_id for shape in index].index(old.shape_id)
    tools["ReplaceImage"](path="deck.pptx", slide=1, shape_index=position, image_path="photo.jpg")
    (picture,) = _pictures(tmp_path / "deck.pptx")
    assert _is_upright(picture.image.blob)


def test_a_background_photo_is_cropped_as_it_is_seen(tmp_path: Path, tools: dict[str, Any]) -> None:
    tools["SetSlideBackground"](path="deck.pptx", slide=1, image_path="photo.jpg")
    (picture,) = _pictures(tmp_path / "deck.pptx")
    assert _is_upright(picture.image.blob)
    assert picture.crop_top > 0.3 and picture.crop_left == 0


def test_a_photo_inserted_in_an_imported_deck_stands_upright() -> None:
    out = BytesIO()
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5])
    prs.save(out)
    deck = inspect_deck(out.getvalue())
    result = edit_deck(
        out.getvalue(),
        deck.revision,
        [
            EditOperation(
                slide_id=deck.slides[0].id, shape_id=None, action="picture", image=_photo()
            )
        ],
    )
    picture = Presentation(BytesIO(result.data)).slides[0].shapes[-1]
    assert picture.height == pytest.approx(3 * picture.width, rel=0.01)
    assert _is_upright(picture.image.blob)


def test_a_photo_added_to_a_word_file_stands_upright(tmp_path: Path) -> None:
    (tmp_path / "photo.jpg").write_bytes(_photo())
    tools = word_tools(tmp_path)
    tools["WriteDocument"](path="d.docx", content="# One\n\ntext")
    tools["AddDocumentImage"](path="d.docx", image_path="photo.jpg")
    document = Document(str(tmp_path / "d.docx"))
    (shape,) = document.inline_shapes
    assert shape.height == pytest.approx(3 * shape.width, rel=0.01)
    (part,) = document.part.package.image_parts
    assert _is_upright(part.blob)


def test_a_photo_is_measured_the_way_it_is_looked_at(tmp_path: Path) -> None:
    upright = Image.new("RGB", (400, 800), "white")
    ImageDraw.Draw(upright).rectangle((50, 80, 250, 200), fill="blue")
    upright.save(tmp_path / "upright.png")
    exif = Image.Exif()
    exif[274] = 6
    upright.transpose(Image.Transpose.ROTATE_90).save(tmp_path / "camera.png", exif=exif)
    seen = measure_picture(tmp_path / "upright.png")
    assert re.search(r"Picture 400x800", seen)
    assert measure_picture(tmp_path / "camera.png") == seen


def test_a_large_cmyk_photo_keeps_its_colours() -> None:
    with Image.open(BytesIO(_photo(mode="CMYK"))) as small:
        large = small.resize((3600, 1200))
    exif = Image.Exif()
    exif[274] = 6
    out = BytesIO()
    large.save(out, "JPEG", exif=exif)
    with Image.open(BytesIO(upright_picture(out.getvalue()))) as image:
        assert (image.format, image.size) == ("JPEG", (1200, 3600))
        assert image.convert("RGB").getpixel((600, 400))[0] > 200


@pytest.mark.parametrize("size", [(300, 150), (1800, 900)])
def test_a_photo_keeps_its_print_resolution(size: tuple[int, int]) -> None:
    exif = Image.Exif()
    exif[274] = 6
    out = BytesIO()
    Image.new("RGB", size).save(out, "JPEG", exif=exif, dpi=(300, 150))
    with Image.open(BytesIO(upright_picture(out.getvalue()))) as image:
        assert image.info["dpi"] == pytest.approx((150, 300), abs=0.1)


def test_a_cmyk_photo_keeps_its_inks_with_its_profile() -> None:
    exif = Image.Exif()
    exif[274] = 6
    out = BytesIO()
    inks = (200, 40, 10, 30)
    Image.new("CMYK", (360, 120), inks).save(out, "JPEG", exif=exif, icc_profile=b"press")
    with Image.open(BytesIO(upright_picture(out.getvalue()))) as image:
        assert (image.mode, image.size) == ("CMYK", (120, 360))
        assert image.info["icc_profile"] == b"press"
        assert image.getpixel((60, 180)) == pytest.approx(inks, abs=3)
