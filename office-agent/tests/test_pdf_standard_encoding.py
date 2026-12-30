"""Page numbering with predefined Type 1 fonts that omit optional /Encoding."""

from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools.office.pdf import PdfToolkit
from coscribe.tools.office.pdf.running_fonts import _Font
from coscribe.tools.office.pdf.verified import PdfEdit


def _book(face: str, explicit: bool, *, head: str = "", foot: str = "Page {n}") -> bytes:
    raw = BytesIO()
    canvas = Canvas(raw, pagesize=(400, 500), invariant=True)
    for i, body in enumerate(("Cover", "Payment terms", "Delivery map"), 1):
        canvas.setFont(face, 12)
        canvas.drawString(40, 245, body)
        if head:
            canvas.setFont("Courier-Bold", 12)
            canvas.drawString(30, 475, head.format(n=i))
        if foot:
            canvas.setFont("Times-Italic" if head else face, 12)
            canvas.drawString(170, 22, foot.format(n=i))
        canvas.showPage()
    canvas.save()
    writer = PdfWriter(clone_from=BytesIO(raw.getvalue()))
    if not explicit:
        for page in writer.pages:
            for ref in page["/Resources"]["/Font"].values():
                font = ref.get_object()
                if not head or font["/BaseFont"] == "/Courier-Bold":
                    font.pop("/Encoding", None)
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


@pytest.mark.parametrize(
    ("head", "foot", "to_update", "warn"),
    [
        ("Lot {n}", "Page {n}", "foot", False),
        ("Page {n}", "Lot {n}", "head", False),
        ("Lot {n}", "Page {n} of 3", "foot", False),
        ("Lot {n}", "Bin {n}", "", True),
        ("Dispatch Page {n}", "Page {n}", "", True),
        ("Lot {n}", "", "", True),
        ("", "", "", False),
    ],
)
def test_auto_renumber_only_a_distinguishable_folio(
    tmp_path: Path, head: str, foot: str, to_update: str, warn: bool
) -> None:
    original = _book("Helvetica", False, head=head, foot=foot)
    source = tmp_path / "source.pdf"
    source.write_bytes(original)
    stage = tmp_path / "stage.pdf"
    ops = [{"op": "move", "pages": "3", "to": 1}]
    edit = PdfEdit(PdfToolkit(tmp_path)._scope, source.name, "out.pdf", ops)
    report = edit.prepare({"source": BytesIO(original)}, stage)
    for new, old in enumerate((3, 1, 2), 1):
        wanted = [("Cover", "Payment terms", "Delivery map")[old - 1]]
        if head:
            wanted.append(head.format(n=new if to_update == "head" else old))
        if foot:
            wanted.append(foot.format(n=new if to_update == "foot" else old))
        assert PdfReader(stage).pages[new - 1].extract_text().splitlines() == wanted
    assert ("Automatic page renumbering was skipped" in report.get("note", "")) == warn
    assert bool(report["receipt"]["allowed_consequences"]) == bool(to_update)
    assert source.read_bytes() == original
