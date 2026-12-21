"""The preview may reuse unchanged pages only when their dependencies match."""

from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from coscribe.tools._pdfium import PDFIUM_LOCK
from coscribe.tools.office.pptx.engine import view_foreign
from coscribe.tools.office.pptx.engine.import_preview import render_preview


def _deck(root: Path) -> Path:
    deck = root / "slides.pptx"
    p = Presentation()
    for label in ("A", "B", "C"):
        slide = p.slides.add_slide(p.slide_layouts[6])
        slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = label
    p.save(str(deck))
    return deck


def _change(deck: Path, number: int) -> None:
    p = Presentation(str(deck))
    p.slides[number - 1].shapes[0].text = "Changed"
    p.save(str(deck))


class _Office:
    def __init__(self, mode: str = "ok"):
        self.calls: list[int | None] = []
        self.mode = mode

    def __call__(
        self,
        state: Path,
        deck: Path,
        target: Path,
        fmt: str,
        timeout: float,
        *,
        page: int | None = None,
        include_hidden_slides: bool = False,
    ) -> str:
        assert include_hidden_slides == (page is None)
        self.calls.append(page)
        if page and self.mode == "fail":
            target.write_bytes(b"incomplete")
            raise ValueError("unsupported")
        if page and self.mode == "corrupt":
            target.write_bytes(b"no pdf")
            return "LibreOffice"
        if page and self.mode == "ignored":
            page = None
        if self.mode == "raced":
            _change(deck, 1)
        selected = [page] if page else [1, 2, 3]
        slides = Presentation(str(deck)).slides
        images = [
            Image.new(
                "RGB", (32, 32), "blue" if slides[i - 1].shapes[0].text == "Changed" else "red"
            )
            for i in selected
        ]
        images[0].save(target, save_all=True, append_images=images[1:])
        return "LibreOffice"


@pytest.mark.parametrize("number", [1, 2, 3])
def test_only_changed_page_is_rendered(
    tmp_path: Path, number: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = _deck(tmp_path)
    office = _Office()
    monkeypatch.setattr(view_foreign, "convert", lambda *a: None)
    monkeypatch.setattr(view_foreign, "convert_with_libreoffice", office)
    before = [view_foreign.foreign_slide_svg(deck, i, tmp_path) for i in range(3)]
    _change(deck, number)
    after = [view_foreign.foreign_slide_svg(deck, i, tmp_path) for i in range(3)]
    assert office.calls == [None, number]
    assert [i + 1 for i in range(3) if before[i] != after[i]] == [number]


@pytest.mark.parametrize("mode", ["ignored", "fail", "corrupt"])
def test_failed_or_ignored_page_filter_falls_back(tmp_path: Path, mode: str) -> None:
    deck = _deck(tmp_path)
    office = _Office(mode)
    render_preview(tmp_path, deck, tmp_path / "old.pdf", 5, office)
    _change(deck, 2)
    new = tmp_path / "new.pdf"
    render_preview(tmp_path, deck, new, 5, office)
    assert office.calls == [None, 2, None]
    with PDFIUM_LOCK, pdfium.PdfDocument(str(new)) as doc:
        assert len(doc) == 3


@pytest.mark.parametrize("change", ["two", "master", "hidden", "external", "reorder"])
def test_a_change_with_other_dependencies_needs_a_full_preview(tmp_path: Path, change: str) -> None:
    deck = _deck(tmp_path)
    office = _Office()
    render_preview(tmp_path, deck, tmp_path / "old.pdf", 5, office)
    _change(deck, 1)
    p = Presentation(str(deck))
    if change == "two":
        p.slides[1].shapes[0].text = "Second"
    elif change == "master":
        p.slide_master.shapes[0].name = "New master"
    elif change == "hidden":
        p.slides[0]._element.set("show", "0")
    elif change == "external":
        p.slides[0].shapes[0].click_action.hyperlink.address = "https://example.org"
    else:
        ids = p._element.sldIdLst
        assert ids is not None
        ids.insert(0, ids[1])
    p.save(str(deck))
    render_preview(tmp_path, deck, tmp_path / "new.pdf", 5, office)
    assert office.calls == [None, None]


def test_file_changed_during_conversion_does_not_publish(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    target = tmp_path / "new.pdf"
    with pytest.raises(ValueError, match="changed during preview"):
        render_preview(tmp_path, deck, target, 5, _Office("raced"))
    assert not target.exists()


@pytest.mark.real_libreoffice
def test_page_range_matches_an_independent_full_render(tmp_path: Path) -> None:
    from coscribe.tools.libreoffice import convert_with_libreoffice

    from .libreoffice_probe import libreoffice_works

    if not libreoffice_works():
        pytest.skip("needs a working LibreOffice")
    deck = _deck(tmp_path)
    new = tmp_path / "updated.pdf"
    full = tmp_path / "complete.pdf"
    render_preview(tmp_path, deck, tmp_path / "original.pdf", 60, convert_with_libreoffice)
    _change(deck, 2)
    render_preview(tmp_path, deck, new, 60, convert_with_libreoffice)
    convert_with_libreoffice(tmp_path, deck, full, "pdf", 60)
    with (
        PDFIUM_LOCK,
        pdfium.PdfDocument(str(new)) as actual,
        pdfium.PdfDocument(str(full)) as expected,
    ):
        assert len(actual) == len(expected) == 3
        for page in range(3):
            assert (
                actual[page].render().to_pil().tobytes()
                == expected[page].render().to_pil().tobytes()
            )
