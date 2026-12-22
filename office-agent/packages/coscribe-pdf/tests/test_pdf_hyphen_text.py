"""PDFium's line-end hyphen marker is not a character a reader can quote or search."""

from pathlib import Path

from coscribe_pdf import page_texts, read_pages
from reportlab.pdfgen.canvas import Canvas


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
