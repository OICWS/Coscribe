"""A named link on an inserted page still goes to its own document's page (Bug 79 in #1609)."""

from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)
from reportlab.pdfgen import canvas

from coscribe.tools.office.document_tools import build_document_tools


def _pdf(path: Path, titles: list[str], mark: int | None, link: bool = False) -> None:
    sheet = canvas.Canvas(str(path))
    for i, title in enumerate(titles):
        sheet.drawString(72, 500, title)
        if link and i == 0:
            sheet.linkURL("https://example.org/", (72, 450, 150, 475))
        sheet.showPage()
    sheet.save()
    writer = PdfWriter(clone_from=path)
    if mark is not None:
        view = [NameObject("/XYZ"), NumberObject(12), NumberObject(345), FloatObject(1.5)]
        dest = ArrayObject([writer.pages[mark].indirect_reference, *view])
        writer.add_named_destination_array(TextStringObject("details"), dest)
    if link:
        action: Any = writer.pages[0].annotations[0].get_object()["/A"]
        action.clear()
        action[NameObject("/S")] = NameObject("/GoTo")
        action[NameObject("/D")] = TextStringObject("details")
    writer.write(path)


def _edit(root: Path, *ops: dict[str, Any], path: str = "cover.pdf") -> PdfReader:
    edit = next(tool for tool in build_document_tools(root) if tool.__name__ == "EditPdf")
    result = edit(path=path, ops=list(ops), save_as="out.pdf")
    assert result["receipt"]["collateral"] == []
    return PdfReader(root / "out.pdf")


def _page(pdf: PdfReader, ref: Any) -> str:
    return pdf.pages[pdf.get_page_number(ref.get_object())].extract_text().split("\n")[0]


def _target(pdf: PdfReader, page: int) -> tuple[str, list[Any]]:
    link = pdf.pages[page - 1].annotations[0].get_object()
    dest = link["/Dest"] if "/Dest" in link else link["/A"]["/D"]
    if isinstance(dest, str):
        dest = pdf.named_destinations[dest].dest_array
    return _page(pdf, dest[0]), list(dest[1:])


@pytest.fixture
def root(tmp_path: Path) -> Path:
    _pdf(tmp_path / "cover.pdf", ["Cover"], 0)
    _pdf(tmp_path / "enclosure.pdf", ["Enclosure", "Technical details"], 1, link=True)
    return tmp_path


def test_a_name_both_documents_use_keeps_its_page_and_view(root: Path) -> None:
    source = PdfReader(root / "enclosure.pdf").named_destinations["details"]
    pdf = _edit(root, {"op": "insert", "from": "enclosure.pdf"})
    assert _target(pdf, 2) == ("Technical details", list(source.dest_array[1:]))
    assert _page(pdf, pdf.named_destinations["details"].dest_array[0]) == "Cover"


def test_two_enclosures_with_one_name_keep_their_own_pages(root: Path) -> None:
    _pdf(root / "second.pdf", ["Second", "Second details"], 1, link=True)
    _pdf(root / "plain.pdf", ["Plain"], None)
    pdf = _edit(
        root,
        {"op": "insert", "from": "enclosure.pdf"},
        {"op": "insert", "from": "second.pdf"},
        path="plain.pdf",
    )
    assert _target(pdf, 2)[0] == "Technical details"
    assert _target(pdf, 4)[0] == "Second details"


def test_the_link_follows_its_page_through_a_later_move(root: Path) -> None:
    pdf = _edit(
        root,
        {"op": "insert", "from": "enclosure.pdf"},
        {"op": "move", "pages": "3", "to": 1},
    )
    assert _target(pdf, 3)[0] == "Technical details"


@pytest.mark.parametrize("dropped", [False, True])
def test_a_link_to_a_page_left_out_is_never_sent_to_another_page(root: Path, dropped: bool) -> None:
    original = (root / "cover.pdf").read_bytes()
    ops: list[dict[str, Any]] = [{"op": "insert", "from": "enclosure.pdf"}]
    if dropped:
        ops.append({"op": "delete", "pages": "3"})
    else:
        ops[0]["pages"] = "1"
    with pytest.raises(ValueError, match="goes to 'details', which is not among"):
        _edit(root, *ops)
    assert (root / "cover.pdf").read_bytes() == original
    assert not (root / "out.pdf").exists()


def test_a_link_nobody_can_mistake_does_not_stop_the_insertion(root: Path) -> None:
    _pdf(root / "plain.pdf", ["Plain"], None)
    pdf = _edit(root, {"op": "insert", "from": "enclosure.pdf", "pages": "1"}, path="plain.pdf")
    assert len(pdf.pages) == 2 and "details" not in pdf.named_destinations


def test_two_actions_may_lead_to_the_same_next_one(root: Path) -> None:
    def go(uri: str, following: Any = None) -> Any:
        action = DictionaryObject()
        action[NameObject("/S")] = NameObject("/URI")
        action[NameObject("/URI")] = TextStringObject(f"https://example.org/{uri}")
        if following is not None:
            action[NameObject("/Next")] = following
        return writer._add_object(action)

    writer = PdfWriter(clone_from=root / "enclosure.pdf")
    last = go("last")
    first = go("first", ArrayObject([go("left", last), go("right", last)]))
    writer.pages[0].annotations[0].get_object()[NameObject("/A")] = first
    writer.write(root / "enclosure.pdf")
    pdf = _edit(root, {"op": "insert", "from": "enclosure.pdf"})
    link = pdf.pages[1].annotations[0].get_object()["/A"]
    assert [step.get_object()["/Next"]["/URI"] for step in link["/Next"]] == [
        "https://example.org/last"
    ] * 2


def test_the_receipt_says_that_a_lock_is_gone(root: Path) -> None:
    writer = PdfWriter(clone_from=root / "cover.pdf")
    writer.encrypt("", "owner", permissions_flag=4)
    writer.write(root / "locked.pdf")
    edit = next(tool for tool in build_document_tools(root) if tool.__name__ == "EditPdf")
    ops = [{"op": "properties", "title": "New"}]
    receipt = edit(path="locked.pdf", ops=ops, save_as="open.pdf")["receipt"]
    assert receipt["not_kept"] == ["encryption and the owner's permissions"]
    receipt = edit(path="cover.pdf", ops=ops, save_as="other.pdf")["receipt"]
    assert "not_kept" not in receipt
