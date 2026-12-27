"""Word exports must display an uploaded photo in the orientation recorded by its camera."""

from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Inches, Twips
from PIL import Image, ImageOps

from coscribe.tools.office.doc.assets import add_doc_asset, read_doc_asset
from coscribe.web.routes.doc import _word_file


def _photo(orientation, size=(192, 96), mode="RGB", kind="JPEG", *, baked=False) -> bytes:
    width, height = size
    im = Image.new("RGB", size)
    for (x, y), color in zip(
        ((0, 0), (1, 0), (0, 1), (1, 1)), ("red", "lime", "blue", "yellow"), strict=True
    ):
        im.paste(
            color, (x * width // 2, y * height // 2, (x + 1) * width // 2, (y + 1) * height // 2)
        )
    metadata = Image.Exif()
    if orientation is not None:
        metadata[274] = orientation
    out = BytesIO()
    if baked:
        im = im.transpose(Image.Transpose.ROTATE_270)
    options = {"lossless": True} if kind == "WEBP" else {"quality": 95}
    im.convert(mode).save(out, kind, exif=metadata, **options)
    return out.getvalue()


def _export(tmp_path, photo, kind="JPEG", *, in_table=False):
    path = tmp_path / "report.md"
    head = "---\ncoscribe: doc\n---\n\n"
    path.write_text(head, encoding="utf-8")
    suffix, mime = ("jpg", "image/jpeg") if kind == "JPEG" else ("webp", "image/webp")
    src = add_doc_asset(path, f"camera.{suffix}", photo)["src"]
    image = f"![Quarterly photo]({src})"
    table = "| Photo | Status |\n| --- | --- |\n" + f"| {image} | Approved |"
    source = head + "Before.\n\n" + (table if in_table else image) + "\n\nAfter.\n"
    path.write_text(source, encoding="utf-8")
    document = Document(BytesIO(_word_file(path, None)))
    assert read_doc_asset(path, src) == (photo, mime)
    assert path.read_text(encoding="utf-8") == source
    assert (document.paragraphs[0].text, document.paragraphs[-1].text) == ("Before.", "After.")
    (shape,) = document.inline_shapes
    (part,) = document.part.package.image_parts
    assert shape._inline.docPr.get("descr") == "Quarterly photo"
    return document, shape, part.blob


def _corners(image):
    im = image.convert("RGB")
    return [
        im.getpixel((im.width * x // 4, im.height * y // 4))
        for x, y in ((1, 1), (3, 1), (1, 3), (3, 3))
    ]


@pytest.mark.parametrize("kind", ["JPEG", "WEBP"])
@pytest.mark.parametrize(
    ("orientation", "operation"),
    [
        (None, None),
        (1, None),
        (2, Image.Transpose.FLIP_LEFT_RIGHT),
        (3, Image.Transpose.ROTATE_180),
        (4, Image.Transpose.FLIP_TOP_BOTTOM),
        (5, Image.Transpose.TRANSPOSE),
        (6, Image.Transpose.ROTATE_270),
        (7, Image.Transpose.TRANSVERSE),
        (8, Image.Transpose.ROTATE_90),
    ],
)
def test_saved_picture_honors_rotation_and_reflection(tmp_path: Path, kind, orientation, operation):
    photo = _photo(orientation, kind=kind)
    _, shape, embedded = _export(tmp_path, photo, kind)
    with Image.open(BytesIO(photo)) as original:
        expected = original.transpose(operation) if operation is not None else original.copy()
    assert (shape.width, shape.height) == tuple(Inches(px / 96) for px in expected.size)
    with Image.open(BytesIO(embedded)) as exported:
        assert exported.size == expected.size
        assert exported.convert("RGB").tobytes() == expected.convert("RGB").tobytes()
        assert exported.getexif().get(274, 1) == 1
        if kind == "WEBP":
            assert exported.format == "PNG"
    if kind == "JPEG" and orientation in (None, 1):
        assert embedded == photo


def test_pre_rotated_webp_is_not_rotated_a_second_time(tmp_path):
    photo = _photo(None, kind="WEBP", baked=True)
    _, shape, embedded = _export(tmp_path, photo, "WEBP")
    assert (shape.width, shape.height) == (Inches(1), Inches(2))
    with Image.open(BytesIO(photo)) as original, Image.open(BytesIO(embedded)) as output:
        assert output.convert("RGB").tobytes() == original.convert("RGB").tobytes()


def test_a_rotated_photo_is_fitted_once_to_the_table_cell(tmp_path):
    doc, shape, _ = _export(tmp_path, _photo(6, (200, 1200)), in_table=True)
    assert shape.width == doc.tables[0].cell(1, 0).width - Twips(200)
    assert shape.height == round(shape.width * 200 / 1200)
    assert doc.tables[0].cell(1, 1).text == "Approved"


def test_an_oriented_cmyk_jpeg_still_exports_as_a_picture(tmp_path):
    photo = _photo(6, mode="CMYK")
    _, shape, embedded = _export(tmp_path, photo)
    assert (shape.width, shape.height) == (Inches(1), Inches(2))
    with Image.open(BytesIO(photo)) as raw, Image.open(BytesIO(embedded)) as output:
        assert _corners(output) == _corners(ImageOps.exif_transpose(raw))
