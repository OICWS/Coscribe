"""CheckDocument must distinguish scans from repeated page furniture (#1609, bug 33)."""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools._check_document import build_check_document_tools


def _scan(label: str, color: str, x: int) -> Image.Image:
    scan = Image.new("RGB", (360, 504), "white")
    ink = ImageDraw.Draw(scan)
    ink.text((32, 100), label, fill="black")
    ink.rectangle((x, 150, x + 80, 290), fill=color)
    return scan


def _check(
    tmp_path: Path,
    pages: list[tuple[Image.Image | str | None, int, int]],
    *,
    unverified: tuple[int, ...] = (),
) -> list[int]:
    path = tmp_path / "receiving-scan.pdf"
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(360, 504))
    for content, x, _ in pages:
        if isinstance(content, str):
            canvas.drawString(30, 400, content)
        elif content is not None:
            canvas.drawImage(ImageReader(content), x, 0 if content.height == 504 else 470)
        canvas.showPage()
    canvas.save()
    writer = PdfWriter()
    for page, (_, _, degrees) in zip(PdfReader(stream).pages, pages, strict=True):
        writer.add_page(page.rotate(degrees))
    writer.write(path)

    before = sha256(path.read_bytes()).digest()
    (check,) = build_check_document_tools(tmp_path, state_dir=tmp_path / "state")
    assert check.__name__ == "CheckDocument"
    result = check(path=path.name)
    assert sha256(path.read_bytes()).digest() == before
    assert result["pages"] == len(pages)
    assert result["checked"] == ["layout"] and result["not_checked"] == {}
    other = [f for f in result["findings"] if f["problem"] != "the page is empty"]
    assert [(f["where"]["page"], f["problem"]) for f in other] == [
        (n, "could not verify image content") for n in unverified
    ]
    return [f["where"]["page"] for f in result["findings"] if f["problem"] == "the page is empty"]


def test_distinct_rotated_receiving_scans_at_the_same_bounds(tmp_path: Path) -> None:
    red = _scan("Receiving: bay A", "red", 30)
    blue = _scan("Inspection: bay B", "blue", 220)
    assert _check(tmp_path, [("Index", 0, 0), (red, 0, 90), (blue, 0, 270)]) == []


def test_identical_body_scans_still_count_as_content(tmp_path: Path) -> None:
    scan = _scan("Receiving: signed", "blue", 120)
    assert _check(tmp_path, [(scan, 0, 0), (scan, 0, 0), (None, 0, 0)]) == [3]


def test_repeated_header_logos_do_not_fill_the_body(tmp_path: Path) -> None:
    logo = Image.new("RGB", (48, 18), "red")
    assert _check(tmp_path, [(logo, 20, 0), (logo, 20, 0), (None, 0, 0)]) == [1, 2, 3]


@pytest.mark.parametrize("last", ["blank", "shifted", "single"])
def test_receiving_scan_controls(tmp_path: Path, last: str) -> None:
    first = _scan("Receiving", "red", 30)
    if last == "single":
        assert _check(tmp_path, [(first, 0, 90)]) == []
    else:
        other = None if last == "blank" else _scan("Inspection", "blue", 220)
        empty = _check(tmp_path, [("Index", 0, 0), (first, 0, 90), (other, 8, 270)])
        assert empty == ([3] if last == "blank" else [])


def test_failed_probe_keeps_the_real_blank_and_reports_uncertainty(tmp_path: Path) -> None:
    scan = _scan("Receiving", "blue", 120)
    with patch("pypdfium2.PdfPage.render", side_effect=RuntimeError("cannot render")):
        assert _check(tmp_path, [(scan, 0, 0), (scan, 0, 0), (None, 0, 0)], unverified=(1, 2)) == [
            3
        ]
