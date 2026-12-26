"""A property edit must not deliver different document titles to different PDF readers."""

from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools.office.pdf import PdfToolkit
from coscribe.tools.office.pdf.verified import PdfEdit

from .test_pdf_running_text import _tools


def _packet(body: str, attributes: str = "") -> bytes:
    return (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><r:RDF '
        'xmlns:r="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:d="http://purl.org/dc/elements/1.1/" xmlns:custom="urn:custom">'
        f'<r:Description r:about="" {attributes}><custom:code>keep</custom:code>{body}'
        "</r:Description></r:RDF></x:xmpmeta>"
    ).encode()


def _book(path: Path, packet: bytes | None) -> None:
    page = Canvas(str(path), invariant=1)
    page.drawString(72, 720, "Quarterly report body")
    page.save()
    writer = PdfWriter(clone_from=PdfReader(path))
    writer.add_metadata({"/Title": "Draft", "/Subject": "Evidence"})
    if packet is not None:
        stream = DecodedStreamObject()
        stream.set_data(packet)
        stream[NameObject("/Type")] = NameObject("/Metadata")
        stream[NameObject("/Subtype")] = NameObject("/XML")
        writer.root_object[NameObject("/Metadata")] = writer._add_object(stream)
    writer.write(path)


def _stage(source: Path, target: str, stage: Path, ops: list[dict[str, Any]]) -> dict[str, Any]:
    edit = PdfEdit(PdfToolkit(source.parent)._scope, source.name, target, ops)
    return edit.prepare({"source": BytesIO(source.read_bytes())}, stage)


_TITLE = (
    '<d:title><r:Alt><r:li xml:lang="x-default">Draft</r:li>'
    '<r:li xml:lang="fr">Brouillon</r:li></r:Alt></d:title>'
)


@pytest.mark.parametrize(
    ("field", "packet"),
    [
        ("title", _packet(_TITLE)),
        ("subject", _packet("<d:description>Evidence</d:description>")),
        ("title", _packet("", 'd:title="Draft"')),
        (
            "title",
            _packet('<d:title><r:Alt><r:li xml:lang="fr">Brouillon</r:li></r:Alt></d:title>'),
        ),
        ("title", _packet(_TITLE + "<d:title>Other title</d:title>")),
        ("subject", b"not an XMP packet"),
        (
            "title",
            _packet(
                '<d:title><r:Alt><r:li xml:lang="x-default" r:resource="urn:other">'
                "Final</r:li></r:Alt></d:title>"
            ),
        ),
        (
            "title",
            _packet(
                '<d:title><r:Alt><r:li xml:lang="x-default">Final</r:li>'
                '<r:li xml:lang="x-default">Draft</r:li></r:Alt></d:title>'
            ),
        ),
    ],
)
def test_conflicting_or_uncertain_xmp_refuses_edit(
    tmp_path: Path, field: str, packet: bytes
) -> None:
    source, copy = tmp_path / "source.pdf", tmp_path / "copy.pdf"
    _book(source, packet)
    _book(copy, None)
    before, existing = source.read_bytes(), copy.read_bytes()
    stage = tmp_path / "private-stage.pdf"
    for destination in (copy.name, ""):
        with pytest.raises(ValueError, match="PDF save refused:.*XMP"):
            _stage(source, destination, stage, [{"op": "properties", field: "Final"}])
        assert source.read_bytes() == before and copy.read_bytes() == existing
        assert not stage.exists()


@pytest.mark.parametrize(
    ("packet", "field", "value"),
    [
        (None, "title", "Final"),
        (_packet("", 'd:title="Final"'), "title", "Final"),
        (_packet('<d:title xmlns:q="urn:metadata">Final</d:title>'), "title", "Final"),
        (_packet("<custom:title>Other title</custom:title>"), "title", "Final"),
        (_packet(_TITLE), "subject", "New subject"),
        (_packet(_TITLE), "title", "Draft"),
        (_packet(_TITLE), "author", "Team"),
        (
            _packet('<custom:asset><r:Description d:title="Photo"/></custom:asset>'),
            "title",
            "Final",
        ),
    ],
)
def test_safe_edit_preserves_packet_and_page(
    tmp_path: Path, packet: bytes | None, field: str, value: str
) -> None:
    source, copy = tmp_path / "source.pdf", tmp_path / "copy.pdf"
    _book(source, packet)
    before = source.read_bytes()
    result = _stage(source, copy.name, copy, [{"op": "properties", field: value}])
    assert source.read_bytes() == before and not result["receipt"]["collateral"]
    saved = PdfReader(copy)
    assert saved.metadata["/" + field.title()] == value
    assert saved.pages[0].extract_text().strip() == "Quarterly report body"
    if packet is None:
        assert "/Metadata" not in saved.root_object
    else:
        assert saved.root_object["/Metadata"].get_data() == packet


def test_conflicting_title_does_not_replace_an_existing_copy(tmp_path: Path) -> None:
    source, copy = tmp_path / "source.pdf", tmp_path / "copy.pdf"
    _book(source, _packet(_TITLE))
    _book(copy, None)
    before, existing = source.read_bytes(), copy.read_bytes()
    change = _tools(tmp_path)["EditPdf"]
    for destination in (copy.name, ""):
        with pytest.raises(ValueError, match="PDF save refused:.*XMP"):
            change(
                path=source.name, ops=[{"op": "properties", "title": "Final"}], save_as=destination
            )
        assert source.read_bytes() == before and copy.read_bytes() == existing
