"""Page numbering with predefined Type 1 fonts that omit optional /Encoding."""

from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools.office.pdf import PdfToolkit
from coscribe.tools.office.pdf.running_fonts import _Font
from coscribe.tools.office.pdf.verified import PdfEdit


def _book(face: str, explicit: bool) -> bytes:
    raw = BytesIO()
    canvas = Canvas(raw, pagesize=(400, 500), invariant=True)
    for i, body in enumerate(("Cover", "Payment terms", "Delivery map"), 1):
        canvas.setFont(face, 12)
        canvas.drawString(40, 245, body)
        canvas.drawString(170, 22, f"Page {i}")
        canvas.showPage()
    canvas.save()
    writer = PdfWriter(clone_from=BytesIO(raw.getvalue()))
    if not explicit:
        for page in writer.pages:
            for ref in page["/Resources"]["/Font"].values():
                ref.get_object().pop("/Encoding", None)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("face", ["Helvetica", "Courier", "Times-Roman"])
@pytest.mark.parametrize("renumber", [True, False])
def test_standard_font_page_numbers_follow_the_requested_move(
    tmp_path: Path, face: str, renumber: bool
) -> None:
    for explicit in (True, False):
        source = tmp_path / "source.pdf"
        original = _book(face, explicit)
        source.write_bytes(original)
        stage = tmp_path / "stage.pdf"
        ops = [{"op": "move", "pages": "3", "to": 1, "renumber": renumber}]
        edit = PdfEdit(PdfToolkit(tmp_path)._scope, source.name, "out.pdf", ops)
        report = edit.prepare({"source": BytesIO(original)}, stage)
        expected = (1, 2, 3) if renumber else (3, 1, 2)
        for page, body, number in zip(
            PdfReader(stage).pages,
            ("Delivery map", "Cover", "Payment terms"),
            expected,
            strict=True,
        ):
            assert page.extract_text().splitlines() == [body, f"Page {number}"]
        assert bool(report["receipt"]["allowed_consequences"]) == renumber
        assert source.read_bytes() == original


@pytest.mark.parametrize("face", ["/Symbol", "/ZapfDingbats", "/CustomSans"])
def test_other_missing_encodings_are_not_guessed(face: str) -> None:
    font = _Font({"/Subtype": "/Type1", "/BaseFont": face})
    assert b"1" not in font.text and b"A" not in font.text


def test_a_descriptor_or_an_existing_encoding_is_not_overridden() -> None:
    font = {"/Subtype": "/Type1", "/BaseFont": "/Helvetica"}
    assert b"1" not in _Font({**font, "/FontDescriptor": {}}).text
    assert b"1" not in _Font({**font, "/Encoding": "/CustomEncoding"}).text
    assert _Font(font).text[b"'"] == "’" and _Font(font).text[b"`"] == "‘"
