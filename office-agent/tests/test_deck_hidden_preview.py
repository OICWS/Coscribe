"""A slide's preview must stay with its physical slide, including hidden slides."""

import hashlib
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt

from coscribe.tools.office.pptx import NotBuiltFromPages
from coscribe.tools.office.pptx.engine import view_foreign

from .libreoffice_probe import libreoffice_works


def _controls(root: Path) -> tuple[Path, Path]:
    visible, hidden = root / "all-visible.pptx", root / "middle-hidden.pptx"
    prs = Presentation()
    for label in ("OPENING FIRST", "HIDDEN BACKUP SECOND", "CLOSING THIRD"):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(0.8))
        box.text = label
        box.text_frame.paragraphs[0].runs[0].font.size = Pt(32)
    prs.save(str(visible))
    with ZipFile(visible) as source, ZipFile(hidden, "w") as clone:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == "ppt/slides/slide2.xml":
                data = data.replace(b"<p:sld ", b'<p:sld show="0" ')
            clone.writestr(entry, data)
    return visible, hidden


@pytest.mark.real_libreoffice
def test_hidden_slide_keeps_its_picture_and_stays_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not libreoffice_works():
        pytest.skip("needs a working LibreOffice")
    monkeypatch.setattr(view_foreign, "convert", lambda *args: None)
    visible, hidden = _controls(tmp_path)
    originals = [p.read_bytes() for p in (visible, hidden)]
    control = view_foreign.foreign_deck(visible, tmp_path)
    deck = view_foreign.foreign_deck(hidden, tmp_path)
    slides = Presentation(str(hidden)).slides
    assert slides[1]._element.get("show") == "0"
    assert [s.slide_id for s in slides] == [s["id"] for s in control["native"]["slides"]]
    assert len(deck["slides"]) == 3 and deck["readOnly"] and deck["native"] is None
    with pytest.raises(ValueError, match="Hidden slides"):
        view_foreign.ImportedSlides.edit(
            hidden,
            "test",
            hashlib.sha256(originals[1]).hexdigest(),
            slides[1].slide_id,
            slides[1].shapes[0].shape_id,
            "text",
            "Wrong slide",
        )
    expected = [view_foreign.foreign_slide_svg(visible, i, tmp_path) for i in range(3)]
    assert len(set(expected)) == 3
    for i, picture in enumerate(expected):
        assert view_foreign.foreign_slide_svg(hidden, i, tmp_path) == picture
    assert [p.read_bytes() for p in (visible, hidden)] == originals


@pytest.mark.parametrize("corrupt", [False, True])
def test_unusable_conversion_never_publishes_shifted_pictures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, corrupt: bool
) -> None:
    def unusable(state: Path, source: Path, target: Path, *args: object, **kwargs: object) -> str:
        if corrupt:
            target.write_bytes(b"not a PDF")
            return "LibreOffice"
        page = Image.new("RGB", (32, 32), "white")
        page.save(target, save_all=True, append_images=[page])
        return "LibreOffice"

    _, hidden = _controls(tmp_path)
    monkeypatch.setattr(view_foreign, "convert", lambda *args: None)
    monkeypatch.setattr(view_foreign, "convert_with_libreoffice", unusable)
    with pytest.raises(NotBuiltFromPages, match="slide count"):
        view_foreign.foreign_slide_svg(hidden, 1, tmp_path)
    assert not list((tmp_path / "foreign-decks").glob("*.pdf"))
