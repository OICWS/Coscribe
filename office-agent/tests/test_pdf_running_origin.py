"""Moving a page changes real running labels, not body identifiers on shifted PDF pages."""

from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import ArrayObject, NameObject, NumberObject, RectangleObject
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools import WorkspaceScope
from coscribe.tools.office.pdf.verified import PdfEdit

from .test_pdf_running_text import _cmap


def _stations(path: Path, y: int, crop: bool, footer: bool, header: bool = False) -> None:
    canvas = Canvas(str(path), pagesize=(595, 842), invariant=1)
    for i, site in enumerate(("Alpha", "Beta", "Gamma"), 1):
        canvas.drawString(100, 480, f"Station {i}")
        canvas.drawString(100, 450, site)
        if footer:
            canvas.drawString(100, 30, f"Page {i}")
        if header:
            canvas.drawString(100, 807, "Service Manual")
        canvas.showPage()
    canvas.save()
    writer = PdfWriter(clone_from=str(path))
    glyphs = _cmap(writer, [(32, 126)])
    for page in writer.pages:
        for ref in page["/Resources"]["/Font"].values():
            font = ref.get_object()
            font[NameObject("/ToUnicode")] = glyphs
            font[NameObject("/FirstChar")] = NumberObject(32)
            font[NameObject("/Widths")] = ArrayObject([NumberObject(556)] * 95)
        page.add_transformation(Transformation().translate(0, y))
        visible = RectangleObject((0, y, 595, y + 842))
        page.mediabox = RectangleObject((0, y - 300, 595, y + 1550)) if crop else visible
        if crop:
            page.cropbox = visible
    writer.write(path)


@pytest.mark.parametrize(
    "y,crop", [(0, False), (-550, False), (550, False), (-550, True), (550, True)]
)
@pytest.mark.parametrize("footer,renumber", [(False, True), (True, True), (True, False)])
def test_body_and_real_footer_use_visible_page_coordinates(
    tmp_path: Path, y: int, crop: bool, footer: bool, renumber: bool
) -> None:
    source, stage = tmp_path / "manual.pdf", tmp_path / "candidate.pdf"
    _stations(source, y, crop, footer)
    before = source.read_bytes()
    edit = PdfEdit(
        WorkspaceScope(tmp_path),
        source.name,
        "export.pdf",
        [{"op": "move", "pages": "3", "to": 1, "renumber": renumber}],
    )
    report = edit.prepare({"source": BytesIO(before)}, stage)
    assert source.read_bytes() == before and not report["receipt"]["collateral"]
    assert not report["receipt"]["unverified"]
    for new, (old, name, page) in enumerate(
        zip((3, 1, 2), ("Gamma", "Alpha", "Beta"), PdfReader(stage).pages, strict=True), 1
    ):
        expected = [f"Station {old}", name] + (
            [f"Page {new if renumber else old}"] if footer else []
        )
        assert page.extract_text().strip().splitlines() == expected
    assert bool(report.get("running_text")) == (footer and renumber)
    if footer and renumber:
        assert report["running_text"][0]["text"] == "Page {n}"


@pytest.mark.parametrize("y,crop", [(-550, False), (550, True)])
def test_offset_header_inference_still_finds_visible_header(
    tmp_path: Path, y: int, crop: bool
) -> None:
    from coscribe.tools.office.pdf.running_text import running_header

    source = tmp_path / "manual.pdf"
    _stations(source, y, crop, False, header=True)
    assert running_header(PdfWriter(clone_from=str(source))) == "Service Manual"
