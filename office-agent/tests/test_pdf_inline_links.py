"""EditPdf links on surviving pages, without outlines or custom page labels."""

from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DictionaryObject, Fit, NameObject
from reportlab.pdfgen import canvas

from coscribe.tools.office.document_tools import build_document_tools


def _inline_links(path: Path, pages: int, removed: int) -> None:
    sheet = canvas.Canvas(str(path), pagesize=(612, 792))
    for number in range(1, pages + 1):
        sheet.drawString(72, 740, f"Original page {number}")
        if number == 1:
            for index, text in enumerate(
                ("Discard direct", "Discard action", "Keep direct", "Keep action", "External")
            ):
                sheet.drawString(72, 680 - 40 * index, text)
        sheet.showPage()
    sheet.save()
    writer = PdfWriter(clone_from=path)
    for index, target in enumerate((removed, removed, removed + 1, removed + 1)):
        y = 675 - 40 * index
        link = writer.add_annotation(
            0,
            Link(rect=(72, y, 200, y + 20), target_page_index=target - 1, fit=Fit.xyz(15, 720, 1)),
        )
        if index % 2:
            link[NameObject("/A")] = DictionaryObject(
                {
                    NameObject("/S"): NameObject("/GoTo"),
                    NameObject("/D"): link.pop("/Dest"),
                }
            )
    writer.add_annotation(0, Link(rect=(72, 515, 200, 535), url="https://example.test/"))
    writer.write(path)


def _links(reader: PdfReader) -> list[tuple[Any, ...]]:
    # Resolve each destination against this file's reachable pages, never the input IDs.
    pages = {page.indirect_reference: i for i, page in enumerate(reader.pages, 1)}
    links = []
    for ref in reader.pages[0]["/Annots"]:
        link = ref.get_object()
        assert link["/Subtype"] == "/Link"
        rect = tuple(link["/Rect"])
        if "/Dest" in link:
            kind, dest = "/Dest", link["/Dest"]
        else:
            action = link["/A"]
            kind = action["/S"]
            if kind == "/URI":
                links.append((rect, kind, action["/URI"]))
                continue
            assert kind == "/GoTo"
            dest = action["/D"]
        links.append((rect, kind, pages.get(dest[0]), *dest[1:]))
    return links


@pytest.mark.parametrize(("op", "pages", "removed"), [("delete", 5, 3), ("keep", 3, 2)])
def test_inline_links_follow_the_surviving_pages(
    tmp_path: Path, op: str, pages: int, removed: int
) -> None:
    source = tmp_path / "inline-links-only.pdf"
    _inline_links(source, pages, removed)
    digest = sha256(source.read_bytes()).digest()
    before = PdfReader(source)
    assert "/Outlines" not in before.root_object and "/PageLabels" not in before.root_object
    links = _links(before)
    assert [link[1:] for link in links] == [
        (kind, target, "/XYZ", 15, 720, 1)
        for target in (removed, removed + 1)
        for kind in ("/Dest", "/GoTo")
    ] + [("/URI", "https://example.test/")]

    edit = next(tool for tool in build_document_tools(tmp_path) if tool.__name__ == "EditPdf")
    operation = (
        {"op": "delete", "pages": "3", "renumber": False}
        if op == "delete"
        else {"op": "keep", "pages": "1,3"}
    )
    edit(path=source.name, ops=[operation], save_as="remaining.pdf")
    assert sha256(source.read_bytes()).digest() == digest
    after = PdfReader(tmp_path / "remaining.pdf")
    retained = [page for i, page in enumerate(before.pages, 1) if i != removed]
    for old, new in zip(retained, after.pages, strict=True):
        assert new.extract_text() == old.extract_text()
        assert new.mediabox == old.mediabox and new.cropbox == old.cropbox
        assert new.get_contents().get_data() == old.get_contents().get_data()
    assert _links(after) == [
        (links[2][0], "/Dest", removed, "/XYZ", 15, 720, 1),
        (links[3][0], "/GoTo", removed, "/XYZ", 15, 720, 1),
        links[4],
    ]
