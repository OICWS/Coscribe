"""EditPdf moves, inserts and removes pages with what belongs to them: labels, the opening page
and layers. What can't go along stops the change, the file untouched."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from coscribe_pdf import PDFIUM_LOCK
from pypdf import PdfReader, PdfWriter
from pypdf.constants import PageLabelStyle
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools.office.document_tools import build_document_tools


def _edit(root: Path, *ops: dict[str, Any], source: str = "book.pdf") -> dict[str, Any]:
    edit = next(t for t in build_document_tools(root) if t.__name__ == "EditPdf")
    return edit(path=source, ops=list(ops), save_as="out.pdf")


def _refusal(root: Path, *ops: dict[str, Any]) -> str:
    """Why the change was refused, after checking that it left every file as it was."""
    before = {path.name: path.read_bytes() for path in root.glob("*.pdf")}
    with pytest.raises(ValueError) as refused:
        _edit(root, *ops)
    assert {path.name: path.read_bytes() for path in root.glob("*.pdf")} == before
    return str(refused.value)


def _book(path: Path, titles: list[str]) -> PdfWriter:
    sheet = Canvas(str(path))
    for title in titles:
        sheet.drawString(72, 500, title)
        sheet.showPage()
    sheet.save()
    return PdfWriter(clone_from=path)


def _out(root: Path) -> PdfReader:
    return PdfReader(root / "out.pdf")


def _titles(pdf: PdfReader) -> list[str]:
    return [page.extract_text().strip() for page in pdf.pages]


def _dict(**entries: Any) -> DictionaryObject:
    return DictionaryObject({NameObject(f"/{key}"): value for key, value in entries.items()})


# --- which pages -----------------------------------------------------------------------------


@pytest.mark.parametrize("pages", ["2-", "-2", "1,3-"])
@pytest.mark.parametrize("op", [{"op": "delete"}, {"op": "keep"}, {"op": "move", "to": 1}])
def test_a_range_without_both_ends_is_refused(tmp_path: Path, op: dict[str, Any], pages: str):
    _book(tmp_path / "book.pdf", ["One", "Two", "Three", "Four"])

    assert "write numbers and ranges" in _refusal(tmp_path, {**op, "pages": pages})


def test_a_page_moved_twice_is_refused_not_duplicated(tmp_path: Path):
    _book(tmp_path / "book.pdf", ["One", "Two", "Three"])

    assert "list each page only once" in _refusal(
        tmp_path, {"op": "move", "pages": "2-3,3", "to": 1}
    )

    _edit(tmp_path, {"op": "move", "pages": "3,2", "to": 1})
    assert _titles(_out(tmp_path)) == ["Three", "Two", "One"]


# --- page labels -----------------------------------------------------------------------------


def _labelled(root: Path) -> None:
    writer = _book(root / "book.pdf", ["Cover", "Terms", "Fees", "Map"])
    writer.set_page_label(0, 0, prefix="Cover")
    writer.set_page_label(1, 2, style=PageLabelStyle.DECIMAL, start=7)
    writer.set_page_label(3, 3, prefix="Map-A")
    writer.write(root / "book.pdf")


@pytest.mark.parametrize("renumber", [True, False])
def test_a_moved_page_keeps_its_label(tmp_path: Path, renumber: bool):
    _labelled(tmp_path)

    _edit(tmp_path, {"op": "move", "pages": "3-4", "to": 1, "renumber": renumber})

    assert _titles(_out(tmp_path)) == ["Fees", "Map", "Cover", "Terms"]
    assert _out(tmp_path).page_labels == ["8", "Map-A", "Cover", "7"]


def test_an_inserted_page_brings_its_label_and_shifts_no_other(tmp_path: Path):
    _labelled(tmp_path)
    appendix = _book(tmp_path / "appendix.pdf", ["Front", "Sites"])
    appendix.set_page_label(0, 1, style=PageLabelStyle.UPPERCASE_ROMAN, prefix="App-", start=3)
    appendix.write(tmp_path / "appendix.pdf")
    _book(tmp_path / "plain.pdf", ["Note"])

    _edit(
        tmp_path,
        {"op": "insert", "from": "appendix.pdf", "pages": "2", "at": 3},
        {"op": "insert", "from": "plain.pdf", "at": 6},
    )

    assert _titles(_out(tmp_path)) == ["Cover", "Terms", "Sites", "Fees", "Map", "Note"]
    assert _out(tmp_path).page_labels == ["Cover", "7", "App-IV", "8", "Map-A", "6"]


def test_labels_that_only_count_the_pages_go_on_counting(tmp_path: Path):
    writer = _book(tmp_path / "book.pdf", ["One", "Two", "Three"])
    writer.set_page_label(0, 2, style=PageLabelStyle.DECIMAL)
    writer.write(tmp_path / "book.pdf")
    _book(tmp_path / "plain.pdf", ["Note"])

    _edit(
        tmp_path,
        {"op": "insert", "from": "plain.pdf", "at": 2},
        {"op": "move", "pages": "4", "to": 1},
    )

    assert _titles(_out(tmp_path)) == ["Three", "One", "Note", "Two"]
    assert _out(tmp_path).page_labels == ["1", "2", "3", "4"]


# --- the page the file opens at --------------------------------------------------------------


def _opening(root: Path, form: str, page: int = 1) -> None:
    writer = _book(root / "book.pdf", ["Cover", "Map", "Notes"])
    place: Any = writer.pages[page].indirect_reference
    if form == "number":
        place = NumberObject(page)
    dest: Any = ArrayObject([place, NameObject("/XYZ"), *map(NumberObject, (0, 400, 2))])
    if form == "name":
        writer.add_named_destination("start", page)
        dest = TextStringObject("start")
    if form in ("action", "chain"):
        dest = _dict(S=NameObject("/GoTo"), D=dest)
    if form == "chain":
        dest[NameObject("/Next")] = _dict(S=NameObject("/Named"), N=NameObject("/Print"))
    writer.root_object[NameObject("/OpenAction")] = dest
    writer.write(root / "book.pdf")


def _opens_at(pdf: PdfReader) -> str:
    opening = pdf.root_object["/OpenAction"]
    dest = opening["/D"] if isinstance(opening, DictionaryObject) else opening
    page = (
        pdf.named_destinations[dest].raw_get("/Page")
        if isinstance(dest, str)
        else list.__getitem__(dest, 0)
    )
    return next(p.extract_text().strip() for p in pdf.pages if p.indirect_reference == page)


@pytest.mark.parametrize("form", ["page", "number", "name", "action", "chain"])
@pytest.mark.parametrize(
    "op",
    [
        {"op": "move", "pages": "2", "to": 3},
        {"op": "delete", "pages": "1"},
        {"op": "keep", "pages": "2-3"},
        {"op": "insert", "from": "plain.pdf", "at": 1},
    ],
)
def test_the_file_still_opens_at_the_same_page(tmp_path: Path, form: str, op: dict[str, Any]):
    _opening(tmp_path, form)
    _book(tmp_path / "plain.pdf", ["Note"])

    _edit(tmp_path, op)

    assert _opens_at(_out(tmp_path)) == "Map"


@pytest.mark.parametrize("form", ["page", "number", "name", "action"])
@pytest.mark.parametrize("op", [{"op": "delete", "pages": "2"}, {"op": "keep", "pages": "1,3"}])
def test_a_file_whose_opening_page_goes_opens_at_its_start(
    tmp_path: Path, form: str, op: dict[str, Any]
):
    _opening(tmp_path, form)

    receipt = _edit(tmp_path, op)["receipt"]

    assert "/OpenAction" not in _out(tmp_path).root_object
    assert "opening page, which was removed" in receipt["allowed_consequences"]


def test_an_opening_that_runs_more_than_the_removed_page_is_refused(tmp_path: Path):
    _opening(tmp_path, "chain")

    assert "opening this file goes to a page being removed" in _refusal(
        tmp_path, {"op": "delete", "pages": "2"}
    )


# --- layers ----------------------------------------------------------------------------------


def _layers(root: Path, base: str, states: str) -> None:
    """A page with a layer for each of `states`, "1" shown and "0" hidden, drawn as a black
    square from left to right, one of them inside a form. Their names are also words of the PDF
    format."""
    names = ("A", "P", "Annots")
    writer = _book(root / "layers.pdf", ["Site plan"])
    page = writer.pages[0]
    groups = [
        writer._add_object(_dict(Type=NameObject("/OCG"), Name=TextStringObject(f"Layer {i}")))
        for i in range(len(states))
    ]
    form = page.get_contents().clone(writer, force_duplicate=True)
    form.set_data(f"/OC /{names[0]} BDC 100 200 50 50 re f EMC".encode())
    form.update(
        _dict(
            Type=NameObject("/XObject"),
            Subtype=NameObject("/Form"),
            BBox=ArrayObject(map(NumberObject, (0, 0, 595, 842))),
            Resources=_dict(Properties=_dict(**{names[0]: groups[0]})),
        )
    )
    content = page.get_contents()
    squares = "".join(
        f"/OC /{names[i]} BDC {100 * i + 100} 200 50 50 re f EMC\n" for i in range(1, len(states))
    )
    content.set_data(content.get_data() + b"\n/Shape Do\n" + squares.encode())
    page[NameObject("/Contents")] = writer._add_object(content)
    resources = page["/Resources"]
    resources[NameObject("/Properties")] = _dict(
        **{names[i]: group for i, group in enumerate(groups) if i}
    )
    resources[NameObject("/XObject")] = _dict(Shape=writer._add_object(form))
    listed = [g for g, state in zip(groups, states, strict=True) if state == "01"[base == "OFF"]]
    key = "ON" if base == "OFF" else "OFF"
    default = _dict(BaseState=NameObject(f"/{base}"), Order=ArrayObject([ArrayObject(groups)]))
    default[NameObject(f"/{key}")] = ArrayObject(listed)
    default[NameObject("/Locked")] = ArrayObject(groups[:1])
    writer.root_object[NameObject("/OCProperties")] = _dict(OCGs=ArrayObject(groups), D=default)
    writer.write(root / "layers.pdf")


def _squares(path: Path, page: int, count: int) -> str:
    with PDFIUM_LOCK, pdfium.PdfDocument(path) as document:
        image = document[page].render().to_pil().convert("L")
    return "".join(
        "1" if image.getpixel((125 + 100 * i, image.height - 225)) < 128 else "0"
        for i in range(count)
    )


@pytest.mark.parametrize("base", ["ON", "OFF"])
@pytest.mark.parametrize("target", ["book.pdf", "own-layers.pdf"])
def test_an_inserted_page_shows_and_hides_the_same_layers(tmp_path: Path, base: str, target: str):
    _layers(tmp_path, "OFF" if base == "ON" else "ON", "01")
    (tmp_path / "layers.pdf").rename(tmp_path / "own-layers.pdf")
    _layers(tmp_path, base, "010")
    _book(tmp_path / "book.pdf", ["Report"])
    assert _squares(tmp_path / "layers.pdf", 0, 3) == "010"

    report = _edit(tmp_path, {"op": "insert", "from": "layers.pdf", "at": 1}, source=target)

    assert _squares(tmp_path / "out.pdf", 0, 3) == "010"
    if target == "own-layers.pdf":
        assert _squares(tmp_path / "out.pdf", 1, 2) == "01"
    assert "layers of the inserted pages" in report["receipt"]["allowed_consequences"]
    layers = _out(tmp_path).root_object["/OCProperties"]
    assert len(layers["/OCGs"]) == (5 if target == "own-layers.pdf" else 3)
    assert layers["/D"]["/Order"][-1]["/Name"] == "Layer 2"


def test_layers_read_by_another_intent_are_refused(tmp_path: Path):
    _layers(tmp_path, "ON", "01")
    writer = PdfWriter(clone_from=tmp_path / "layers.pdf")
    writer.root_object["/OCProperties"]["/D"][NameObject("/Intent")] = NameObject("/Design")
    writer.write(tmp_path / "layers.pdf")
    _book(tmp_path / "book.pdf", ["Report"])

    assert "layers whose visibility" in _refusal(tmp_path, {"op": "insert", "from": "layers.pdf"})
