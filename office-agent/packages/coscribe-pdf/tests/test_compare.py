"""The public API operates on immutable PDF bytes with no host or adapter."""

from io import BytesIO
from typing import Any

from coscribe_pdf import Scope, compare
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from reportlab.pdfgen.canvas import Canvas


def _document() -> bytes:
    output = BytesIO()
    canvas = Canvas(output, invariant=1)
    for n in (1, 2, 3):
        canvas.drawString(40, 700, f"Page {n}")
        if n == 1:
            canvas.bookmarkPage("cover")
            canvas.addOutlineEntry("Cover", "cover")
            canvas.acroForm.textfield(name="customer", x=80, y=100)
            canvas.linkURL("https://example.org", (10, 10, 80, 40))
        canvas.showPage()
    canvas.save()
    return output.getvalue()


def _save(writer: PdfWriter) -> bytes:
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _footer(writer: PdfWriter, n: int) -> None:
    page = writer.pages[n - 1]
    stream = DecodedStreamObject()
    content: Any = page["/Contents"]
    stream.set_data(content.get_data() + b"\nBT /F1 12 Tf 10 20 Td (Footer) Tj ET\n")
    page[NameObject("/Contents")] = writer._add_object(stream)


def test_only_selected_pages_can_receive_footers() -> None:
    original = _document()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))
    scope = Scope(pages=frozenset({2, 3}))
    _footer(writer, 2)
    _footer(writer, 3)
    clean = compare(original, _save(writer), scope)
    assert clean.requested == ["page 2", "page 3"]
    assert not clean.collateral and not clean.unverified
    _footer(writer, 1)
    assert compare(original, _save(writer), scope).collateral == ["page 1"]
    unchanged = compare(original, original, scope)
    assert unchanged.unchanged == clean.requested
    assert not unchanged.requested


def test_lost_bookmark_and_detached_widget_are_not_page_edits() -> None:
    original = _document()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))
    del writer.root_object["/Outlines"]
    annots: Any = writer.pages[0]["/Annots"]
    del annots[0]
    report = compare(original, _save(writer), Scope(pages=frozenset({1})))
    assert report.collateral == ["outline 1", "widget customer on page 1"]
    assert report.unchanged == ["page 1"]


def test_links_are_scoped_separately_from_page_content_and_fields() -> None:
    original = _document()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))
    annots: Any = writer.pages[0]["/Annots"]
    del annots[1]
    writer.pages[1].rotate(90)
    writer.pages[2].cropbox.upper_right = (120, 140)
    scope = Scope(annotations=frozenset({1}), fields=frozenset({"customer"}))
    report = compare(original, _save(writer), scope)
    assert report.requested == ["links on page 1"]
    assert report.unchanged == ["field customer"]
    assert report.collateral == ["geometry on page 2", "geometry on page 3"]


def test_field_edit_allows_appearance_but_not_a_lost_widget() -> None:
    from pypdf.generic import TextStringObject

    original = _document()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))
    annots: Any = writer.pages[0]["/Annots"]
    annots[0].get_object()[NameObject("/V")] = TextStringObject("Alice")
    scope = Scope(fields=frozenset({"customer"}))
    report = compare(original, _save(writer), scope)
    assert report.requested == ["field customer"]
    assert report.allowed == ["widget customer on page 1"]
    del annots[0]
    assert compare(original, _save(writer), scope).collateral == ["widget customer on page 1"]


def test_missing_target_and_resource_change() -> None:
    original = _document()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))
    resources: Any = writer.pages[0]["/Resources"]
    del resources["/Font"]
    report = compare(original, _save(writer), Scope(pages=frozenset({5})))
    assert report.unverified == ["missing page 5"]
    assert report.collateral == ["page 1"]
