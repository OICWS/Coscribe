"""The engine on its own, installed without the app."""

from __future__ import annotations

from pathlib import Path

from coscribe_pdf import Page, page_texts, read_pages, readable
from reportlab.pdfgen.canvas import Canvas


def test_pages_are_physical_and_numbered_from_one(tmp_path: Path) -> None:
    path = tmp_path / "three.pdf"
    canvas = Canvas(str(path))
    for text in ("One", "Two", "Three"):
        canvas.drawString(80, 700, text)
        canvas.showPage()
    canvas.save()

    assert read_pages(path, start_page=2) == [
        Page(2, "Two", cjk_radicals=False),
        Page(3, "Three", cjk_radicals=False),
    ]
    assert page_texts(path, start_page=3, end_page=9) == [(3, "Three")]
    assert page_texts(path, start_page=4) == []


def test_readable_maps_radicals_and_compatibility_ideographs_back() -> None:
    assert readable("⽬") == "目"  # ⽬ (KANGXI RADICAL EYE) is 目
    assert readable("豈") == "豈"  # a compatibility ideograph
    assert readable("目") == "目" and readable("A") == "A"


def test_wrapped_hyphen_remains_searchable(tmp_path: Path) -> None:
    path = tmp_path / "portal.pdf"
    canvas = Canvas(str(path), invariant=True)
    for lines in (
        ("self-", "service portal"),
        ("self-service portal",),
        ("Use seven", "days"),
        ("self", "service portal"),
    ):
        text = canvas.beginText(40, 400)
        for line in lines:
            text.textLine(line)
        canvas.drawText(text)
        canvas.showPage()
    canvas.save()

    original = path.read_bytes()
    assert page_texts(path) == [
        (1, "self-service portal"),
        (2, "self-service portal"),
        (3, "Use seven\ndays"),
        (4, "self\nservice portal"),
    ]
    assert [page.number for page in read_pages(path) if "self-service" in page.text] == [1, 2]
    assert path.read_bytes() == original
