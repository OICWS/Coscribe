"""EditPdf deletion keeps viewer labels and outline destinations with the surviving pages."""

from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.constants import PageLabelStyle
from pypdf.generic import Fit, NameObject
from reportlab.pdfgen import canvas

from coscribe.tools.office.document_tools import build_document_tools


def _book(root: Path, titles: list[str], first: int = 1) -> PdfWriter:
    sheet = canvas.Canvas(str(root / "printed.pdf"))
    for i, title in enumerate(titles):
        sheet.bookmarkPage(title)
        sheet.drawString(72, 500, title)
        sheet.drawString(280, 30, f"Page {first + i}")
        if i == 0:
            sheet.linkRect("Last", titles[-1], (72, 450, 150, 475))
            sheet.linkURL("https://example.org/", (72, 400, 150, 425))
        sheet.showPage()
    sheet.save()
    return PdfWriter(clone_from=root / "printed.pdf")


def _delete(root: Path, writer: PdfWriter, page: int, renumber: bool = False) -> PdfReader:
    source = root / "navigation-controls.pdf"
    writer.write(source)
    digest = sha256(source.read_bytes()).digest()
    edit = next(tool for tool in build_document_tools(root) if tool.__name__ == "EditPdf")
    edit(
        path=source.name,
        ops=[{"op": "delete", "pages": str(page), "renumber": renumber}],
        save_as="remaining.pdf",
    )
    assert sha256(source.read_bytes()).digest() == digest
    return PdfReader(root / "remaining.pdf")


def _five(root: Path) -> PdfWriter:
    writer = _book(root, ["Cover", "Intro", "Seven", "Eight", "Nine"])
    writer.set_page_label(0, 0, prefix="Cover")
    writer.set_page_label(1, 1, style=PageLabelStyle.LOWERCASE_ROMAN, prefix="Intro-", start=4)
    writer.set_page_label(2, 4, style=PageLabelStyle.DECIMAL, prefix="Appendix-", start=7)
    parent = writer.add_outline_item(title="Appendix", page_number=2)
    writer.add_outline_item(title="Eight", page_number=3, parent=parent, fit=Fit.xyz(12, 345, 1.5))
    leaf = writer.add_outline_item(title="Seven", page_number=2, parent=parent).get_object()
    leaf[NameObject("/Dest")] = leaf["/A"]["/D"]
    del leaf["/A"]
    writer.add_outline_item(title="Nine", page_number=4)
    assert writer.page_labels == ["Cover", "Intro-iv", "Appendix-7", "Appendix-8", "Appendix-9"]
    return writer


@pytest.mark.parametrize("renumber", [False, True])
def test_explicit_labels_follow_pages_independently_of_printed_numbers(
    tmp_path: Path, renumber: bool
):
    result = _delete(tmp_path, _five(tmp_path), 3, renumber)
    assert result.page_labels == ["Cover", "Intro-iv", "Appendix-8", "Appendix-9"]
    printed = [1, 2, 3, 4] if renumber else [1, 2, 4, 5]
    assert [p.extract_text().splitlines()[-1] for p in result.pages] == [
        f"Page {i}" for i in printed
    ]


def test_deleted_bookmark_target_keeps_live_child_and_its_view(tmp_path: Path):
    result = _delete(tmp_path, _five(tmp_path), 3)
    pages = [page.indirect_reference for page in result.pages]
    assert [p.extract_text().splitlines()[0] for p in result.pages] == [
        "Cover",
        "Intro",
        "Eight",
        "Nine",
    ]
    outlines = result.root_object["/Outlines"]
    parent = outlines["/First"]
    assert parent["/Title"] == "Appendix"
    assert "/A" not in parent and "/Dest" not in parent
    child = parent["/First"]
    assert child["/Title"] == "Eight"
    assert child["/A"]["/D"] == [pages[2], "/XYZ", 12, 345, 1.5]
    assert child.get("/Parent") == parent.indirect_reference
    assert parent.get("/Last") == child.indirect_reference
    assert parent["/Count"] == 1 and "/Next" not in child
    assert parent["/Next"]["/A"]["/D"][0] == pages[3]
    assert outlines["/Count"] == 3


@pytest.mark.parametrize("deleted", [1, 2])
def test_reported_sparse_label_and_bookmark_controls(tmp_path: Path, deleted: int):
    writer = _book(tmp_path, ["Cover", "Procedures", "Contacts"], first=10)
    writer.set_page_label(0, 0, style=PageLabelStyle.LOWERCASE_ROMAN)
    writer.set_page_label(1, 2, style=PageLabelStyle.DECIMAL, prefix="Guide-", start=7)
    writer.add_outline_item(title="Cover", page_number=0)
    parent = writer.add_outline_item(title="Operations", page_number=2)
    writer.add_outline_item(title="Procedures", page_number=1, parent=parent)
    writer.add_outline_item(title="Contacts", page_number=2, parent=parent)
    result = _delete(tmp_path, writer, deleted)
    pages = [p.indirect_reference for p in result.pages]
    expected = {"Operations": pages[1], "Contacts": pages[1]}
    expected["Procedures" if deleted == 1 else "Cover"] = pages[0]

    def targets(items: list[Any]) -> dict[str, Any]:
        found = {}
        for item in items:
            if isinstance(item, list):
                found.update(targets(item))
            else:
                found[item.title] = item.raw_get("/Page")
        return found

    assert targets(result.outline) == expected
    assert result.page_labels == ["Guide-7" if deleted == 1 else "i", "Guide-8"]
    assert [p.extract_text().splitlines()[-1] for p in result.pages] == [
        "Page 11" if deleted == 1 else "Page 10",
        "Page 12",
    ]


def test_plain_labels_and_surviving_links(tmp_path: Path):
    result = _delete(tmp_path, _book(tmp_path, ["Cover", "Discard", "Last"]), 2)
    assert "/PageLabels" not in result.root_object
    assert result.page_labels == ["1", "2"]
    local, external = result.pages[0]["/Annots"]
    assert local.get_object()["/Dest"] == [result.pages[1].indirect_reference, "/Fit"]
    assert external.get_object()["/A"]["/URI"] == "https://example.org/"


def test_split_number_tree_and_named_bookmarks_in_closed_group(tmp_path: Path):
    from pypdf.generic import ArrayObject, DictionaryObject, NumberObject, TextStringObject

    writer = _book(tmp_path, ["Cover", "Two", "Three", "Four"])
    writer.set_page_label(0, 3, style=PageLabelStyle.DECIMAL, prefix="Part-", start=5)
    tree = writer.root_object["/PageLabels"]
    tree[NameObject("/Limits")] = ArrayObject([NumberObject(0), NumberObject(0)])
    writer.root_object[NameObject("/PageLabels")] = DictionaryObject(
        {NameObject("/Kids"): ArrayObject([writer._add_object(tree)])}
    )
    group = writer.add_outline_item(title="Group", page_number=0, is_open=False)
    for name, index in [("Two", 1), ("Four", 3)]:
        writer.add_named_destination(name, index)
        child = writer.add_outline_item(title=name, page_number=index, parent=group).get_object()
        child[NameObject("/Dest")] = TextStringObject(name)
        del child["/A"]
    result = _delete(tmp_path, writer, 2)
    assert result.page_labels == ["Part-5", "Part-7", "Part-8"]
    outline = result.root_object["/Outlines"]
    parent = outline["/First"]
    assert outline["/Count"] == 1 and parent["/Count"] == -1
    assert parent["/First"]["/Dest"] == "Four"
    assert parent.get("/First") == parent.get("/Last")
    assert result.named_destinations["Four"].raw_get("/Page") == result.pages[2].indirect_reference
