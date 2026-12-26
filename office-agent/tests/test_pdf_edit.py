"""EditPdf: pages in, out and moved on a PDF the person gave, its properties kept, and CJK text
a PDF maker mapped to radicals made to read back as the characters on the page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    StreamObject,
    TextStringObject,
)
from reportlab.pdfgen import canvas

from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.pdf.edit import repaired_cmap


def _tools(root: Path) -> dict[str, Any]:
    return {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]


def _pdf(path: Path, labels: list[str], **properties: str) -> None:
    sheet = canvas.Canvas(str(path))
    for label in labels:
        sheet.drawString(100, 700, label)
        sheet.showPage()
    sheet.setTitle(properties.get("title", ""))
    sheet.setAuthor(properties.get("author", ""))
    sheet.save()


def _texts(path: Path) -> list[str]:
    return [page.extract_text().strip() for page in PdfReader(str(path)).pages]


def test_pages_go_in_out_and_move_and_the_files_properties_stay(tmp_path: Path):
    _pdf(tmp_path / "book.pdf", ["p1", "p2", "p3", "p4"], title="Guide", author="Team")
    _pdf(tmp_path / "toc.pdf", ["contents"])

    report = _tools(tmp_path)["EditPdf"](
        path="book.pdf",
        ops=[
            {"op": "insert", "from": "toc.pdf", "at": 2},
            {"op": "delete", "pages": "4"},
            {"op": "move", "pages": "4", "to": 3},
            {"op": "properties", "subject": "Unit plan"},
        ],
    )

    assert _texts(tmp_path / "book.pdf") == ["p1", "contents", "p4", "p2"]
    assert report["pages"] == 4
    assert report["properties"] == {"title": "Guide", "author": "Team", "subject": "Unit plan"}


def test_properties_the_file_leaves_null_are_not_reported_as_text(tmp_path: Path):
    _pdf(tmp_path / "book.pdf", ["p1", "p2"], title="Guide", author="Team")
    data = (tmp_path / "book.pdf").read_bytes()
    # Same length, so the file's cross-reference offsets still hold.
    for value in (b"(Guide)", b"(Team)", b"(unspecified)"):
        data = data.replace(value, b"null".ljust(len(value)))
    (tmp_path / "book.pdf").write_bytes(data)

    report = _tools(tmp_path)["EditPdf"](path="book.pdf", ops=[{"op": "delete", "pages": "1"}])

    assert report["properties"] == {}


def test_a_wrong_page_or_an_empty_result_is_refused_and_the_file_stays(tmp_path: Path):
    _pdf(tmp_path / "book.pdf", ["p1", "p2"])
    tools = _tools(tmp_path)

    with pytest.raises(ValueError, match=r"ops\[0\] \(delete\): pages '3'"):
        tools["EditPdf"](path="book.pdf", ops=[{"op": "delete", "pages": "3"}])
    with pytest.raises(ValueError, match="every page"):
        tools["EditPdf"](path="book.pdf", ops=[{"op": "delete", "pages": "1-2"}])
    with pytest.raises(ValueError, match="insert, delete, move, properties or running_text"):
        tools["EditPdf"](path="book.pdf", ops=[{"op": "rotate"}])
    assert _texts(tmp_path / "book.pdf") == ["p1", "p2"]


def _radical_pdf(path: Path) -> None:
    """A page whose "AB" maps to the Kangxi radicals ⽬ (U+2F6C) and ⾦ (U+2FA6), as Chrome's PDF
    output does for 目 and 金 set in Noto Sans CJK."""
    _pdf(path, ["AB"])
    writer = PdfWriter(clone_from=PdfReader(str(path)))
    cmap = StreamObject()
    cmap.set_data(
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        b"1 begincodespacerange <00> <FF> endcodespacerange\n"
        b"1 beginbfchar\n<41> <2F6C>\nendbfchar\n"
        b"1 beginbfrange\n<42> <42> <2FA6>\nendbfrange\n"
        b"endcmap CMapName currentdict /CMap defineresource pop end end\n"
    )
    for font in writer.pages[0]["/Resources"]["/Font"].values():
        font.get_object()[NameObject("/ToUnicode")] = writer._add_object(cmap)
    with path.open("wb") as handle:
        writer.write(handle)


def test_chinese_text_mapped_to_radicals_is_flagged_on_reading_and_repaired_on_saving(
    tmp_path: Path,
):
    _radical_pdf(tmp_path / "toc.pdf")
    tools = _tools(tmp_path)

    before = tools["ReadPdf"](path="toc.pdf")
    report = tools["EditPdf"](path="toc.pdf", ops=[], save_as="fixed.pdf")
    after = tools["ReadPdf"](path="fixed.pdf")

    assert "⽬⾦" in before and "radicals" in before
    assert report["fonts_whose_text_was_repaired"] == 1
    assert "目金" in after and "radicals" not in after


def test_radicals_inside_a_form_the_page_draws_are_repaired_too(tmp_path: Path):
    _radical_pdf(tmp_path / "toc.pdf")
    writer = PdfWriter(clone_from=PdfReader(str(tmp_path / "toc.pdf")))
    page = writer.pages[0]
    form = page.get_contents().clone(writer, force_duplicate=True)
    form.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): page.mediabox,
            NameObject("/Resources"): page["/Resources"],
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Stamp"): writer._add_object(form)})}
    )
    drawing = StreamObject()
    drawing.set_data(b"/Stamp Do")
    page[NameObject("/Contents")] = writer._add_object(drawing)
    writer.write(tmp_path / "toc.pdf")
    tools = _tools(tmp_path)
    assert "⽬⾦" in tools["ReadPdf"](path="toc.pdf")

    report = tools["EditPdf"](path="toc.pdf", ops=[], save_as="fixed.pdf")

    assert report["fonts_whose_text_was_repaired"] == 1
    assert "目金" in tools["ReadPdf"](path="fixed.pdf")


@pytest.mark.parametrize("fonts", [1, 2])
def test_a_radical_drawn_apart_from_its_ideograph_stays_through_a_title_edit(
    tmp_path: Path, fonts: int
):
    """The typeface draws ⽬ and 目 with two glyphs, in one font or cut into two."""
    _pdf(tmp_path / "terms.pdf", ["AB", "AB"])
    writer = PdfWriter(clone_from=PdfReader(str(tmp_path / "terms.pdf")))
    shared = next(iter(writer.pages[0]["/Resources"]["/Font"].values())).get_object()
    maps = [b"<41> <2F6C>\n<42> <76EE>"] if fonts == 1 else [b"<41> <2F6C>", b"<42> <76EE>"]
    for number, page in enumerate(writer.pages):
        cmap = StreamObject()
        data = maps[number % fonts]
        cmap.set_data(b"1 beginbfchar\n" + data + b"\nendbfchar\n")
        font = DictionaryObject(shared)
        font[NameObject("/BaseFont")] = NameObject(f"/ABCDE{number}+Terms")
        font[NameObject("/ToUnicode")] = writer._add_object(cmap)
        page["/Resources"][NameObject("/Font")] = DictionaryObject(
            {NameObject("/F1"): writer._add_object(font)}
        )
    writer.write(tmp_path / "terms.pdf")
    before = _texts(tmp_path / "terms.pdf")
    assert "⽬" in "".join(before)

    report = _tools(tmp_path)["EditPdf"](
        path="terms.pdf", ops=[{"op": "properties", "title": "Terms"}]
    )

    assert _texts(tmp_path / "terms.pdf") == before
    assert report["fonts_whose_text_was_repaired"] == 0


def _tag_pages(writer: PdfWriter, elements: list[DictionaryObject]) -> None:
    """A structure tree with one of `elements` for the marked content 0 of each page."""
    root = DictionaryObject({NameObject("/Type"): NameObject("/StructTreeRoot")})
    writer.root_object[NameObject("/StructTreeRoot")] = writer._add_object(root)
    nums, kids = ArrayObject(), ArrayObject()
    for number, (page, element) in enumerate(zip(writer.pages, elements, strict=True)):
        page[NameObject("/StructParents")] = NumberObject(number)
        element[NameObject("/S")] = NameObject("/Span")
        element[NameObject("/P")] = root.indirect_reference
        element[NameObject("/Pg")] = page.indirect_reference
        element[NameObject("/K")] = NumberObject(0)
        kids.append(writer._add_object(element))
        nums.extend([NumberObject(number), ArrayObject([kids[-1]])])
    root[NameObject("/K")] = kids
    root[NameObject("/ParentTree")] = DictionaryObject({NameObject("/Nums"): nums})


@pytest.mark.parametrize(
    "spelled",
    [
        b"/Span << /ActualText <feff76ee> >> BDC",
        b"/Span <</ActualText (\\376\\377v\\356)>> BDC",
        b"/Span /Meant BDC",
        b"/Span << /MCID 0 >> BDC",
    ],
    ids=["hex", "literal", "property list", "structure"],
)
@pytest.mark.parametrize("op", ["title", "delete", "insert"])
def test_a_radical_stays_where_the_file_spells_out_the_ideograph(
    tmp_path: Path, spelled: bytes, op: str
):
    """Cairo and Chrome share one glyph between ⽬ and 目, map it to ⽬ and write 目 beside it."""
    _radical_pdf(tmp_path / "terms.pdf")
    writer = PdfWriter(clone_from=PdfReader(str(tmp_path / "terms.pdf")))
    writer.append(PdfReader(str(tmp_path / "terms.pdf")))
    text = DictionaryObject({NameObject("/ActualText"): TextStringObject("目")})
    page = writer.pages[1]
    for marked in writer.pages if b"/MCID" in spelled else [page]:
        content = marked.get_contents()
        content.set_data(spelled + b"\n" + content.get_data() + b"\nEMC")
        marked[NameObject("/Contents")] = writer._add_object(content)
    if b"/Meant" in spelled:
        page["/Resources"][NameObject("/Properties")] = DictionaryObject(
            {NameObject("/Meant"): text}
        )
    elif b"/MCID" in spelled:
        _tag_pages(writer, [DictionaryObject(), text])
    writer.write(tmp_path / "terms.pdf")
    _pdf(tmp_path / "book.pdf", ["cover"])
    ops = {
        "title": {"op": "properties", "title": "Terms"},
        "delete": {"op": "delete", "pages": "2"},
        "insert": {"op": "insert", "from": "terms.pdf", "pages": "1"},
    }

    name = "book.pdf" if op == "insert" else "terms.pdf"
    _tools(tmp_path)["EditPdf"](path=name, ops=[ops[op]])

    assert "⽬" in "".join(_texts(tmp_path / name))


def test_only_the_characters_side_of_a_cmap_changes():
    cmap = (
        b"2 beginbfchar\n<2F6C> <2F6C>\n<0003> <0020>\nendbfchar\n"
        b"2 beginbfrange\n<2F00> <2F01> <2F6C>\n<0010> <0011> [<2FA6> <0041>]\nendbfrange\n"
    )

    fixed = repaired_cmap(cmap)

    assert b"<2F6C> <76EE>" in fixed  # the glyph code stays, the character becomes 目
    assert b"<0003> <0020>" in fixed
    assert b"<2F00> <2F01> [<76EE> <77DB>]" in fixed  # a run of radicals, spelled out
    assert b"<0010> <0011> [<91D1> <0041>]" in fixed


def test_a_copy_of_a_pdf_in_a_read_only_folder_needs_no_write_access_there(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    _pdf(shared / "book.pdf", ["p1", "p2"])
    tools = {
        tool.__name__: tool  # type: ignore[attr-defined]
        for tool in build_document_tools(work, extra_readable=[shared])
    }

    tools["EditPdf"](
        path=str(shared / "book.pdf"), ops=[{"op": "delete", "pages": "2"}], save_as="copy.pdf"
    )

    assert _texts(work / "copy.pdf") == ["p1"]
    assert _texts(shared / "book.pdf") == ["p1", "p2"]
    with pytest.raises(PermissionError):
        tools["EditPdf"](path=str(shared / "book.pdf"), ops=[])


@pytest.mark.parametrize(
    "op", [{"op": "delete", "pages": "2"}, {"op": "insert", "from": "new.pdf", "at": 2}]
)
def test_a_position_from_an_older_pdf_cannot_change_the_cover(tmp_path: Path, op: dict[str, Any]):
    book = tmp_path / "book.pdf"
    _pdf(book, ["cover", "end"])
    _pdf(tmp_path / "new.pdf", ["preface"])
    reader = _tools(tmp_path)
    assert "end" in reader["ReadPdf"](path="book.pdf", start_page=2)
    _tools(tmp_path)["EditPdf"](path="book.pdf", ops=[{"op": "insert", "from": "new.pdf", "at": 1}])
    before = book.read_bytes()
    with pytest.raises(ValueError, match="changed.*Read"):
        reader["EditPdf"](path="book.pdf", ops=[op])
    assert book.read_bytes() == before
    assert _texts(book) == ["preface", "cover", "end"]


@pytest.mark.parametrize(
    "ops",
    [[{"op": "properties", "title": "Guide"}], [{"op": "insert", "from": "new.pdf"}], []],
    ids=["properties", "append", "empty"],
)
def test_unpositioned_save_cannot_refresh_a_stale_page_selection(
    tmp_path: Path, ops: list[dict[str, Any]]
) -> None:
    book = tmp_path / "book.pdf"
    _pdf(book, ["cover", "end"])
    _pdf(tmp_path / "new.pdf", ["preface"])
    reader = _tools(tmp_path)
    reader["ReadPdf"](path=book.name)
    _tools(tmp_path)["EditPdf"](path=book.name, ops=[{"op": "insert", "from": "new.pdf", "at": 1}])
    saved = book.read_bytes()
    with pytest.raises(ValueError, match="changed.*Read"):
        reader["EditPdf"](path=book.name, ops=ops)
    assert book.read_bytes() == saved
    with pytest.raises(ValueError, match="changed.*Read"):
        reader["EditPdf"](path=book.name, ops=[{"op": "delete", "pages": "2"}])
    assert book.read_bytes() == saved

    reader["ReadPdf"](path=book.name)
    reader["EditPdf"](path=book.name, ops=[{"op": "delete", "pages": "3"}])
    assert _texts(book)[:2] == ["preface", "cover"]


def _first_only(root: Path) -> PdfReader:
    source = root / "fields.pdf"
    original = source.read_bytes()
    _tools(root)["EditPdf"](
        path="fields.pdf",
        ops=[{"op": "delete", "pages": "2-3", "renumber": False}],
        save_as="first-only.pdf",
    )
    assert source.read_bytes() == original
    result = PdfReader(root / "first-only.pdf")
    assert len(result.pages) == 1
    before = PdfReader(source).pages[0]
    after = result.pages[0]
    assert after.extract_text() == before.extract_text()
    assert after.mediabox == before.mediabox
    assert after.get_contents().get_data() == before.get_contents().get_data()
    return result


def test_delete_prunes_form_and_keeps_first_field_fillable(tmp_path: Path):
    sheet = canvas.Canvas(str(tmp_path / "fields.pdf"))
    for i, name in enumerate(("KeepOne", "DropTwo", "DropThree"), 1):
        sheet.drawString(72, 745, f"Page {i}: internal form")
        sheet.acroForm.textfield(
            name=name, tooltip=name, x=72, y=690, width=150, height=25, value=""
        )
        sheet.showPage()
    sheet.save()

    result = _first_only(tmp_path)
    (widget,) = result.pages[0]["/Annots"]
    assert widget.get_object()["/T"] == "KeepOne"
    assert set(result.get_fields() or {}) == {"KeepOne"}
    assert result.root_object["/AcroForm"]["/Fields"] == [widget]
    assert widget.get_object()["/DV"] == ""
    assert widget.get_object().get("/P") == result.pages[0].indirect_reference
    original = PdfReader(tmp_path / "fields.pdf").pages[0]["/Annots"][0].get_object()
    assert widget.get_object()["/AP"]["/N"].get_data() == original["/AP"]["/N"].get_data()

    copy = PdfWriter(clone_from=result)
    copy.update_page_form_field_values(copy.pages[0], {"KeepOne": "Filled"}, auto_regenerate=False)
    copy.write(tmp_path / "filled.pdf")
    reopened = PdfReader(tmp_path / "filled.pdf")
    assert reopened.get_form_text_fields() == {"KeepOne": "Filled"}
    assert b"Filled" in reopened.pages[0]["/Annots"][0].get_object()["/AP"]["/N"].get_data()


def test_delete_keeps_radio_parent_and_surviving_widget(tmp_path: Path):
    sheet = canvas.Canvas(str(tmp_path / "fields.pdf"))
    for i, choice in enumerate(("First", "Second", "Third")):
        sheet.drawString(72, 745, "Choose")
        if i:
            sheet.acroForm.radio(name="Gone", value=choice, selected=i == 1, x=100, y=690)
        sheet.acroForm.radio(name="Choice", value=choice, selected=i == 0, x=72, y=690)
        sheet.showPage()
    sheet.save()

    result = _first_only(tmp_path)
    (parent,) = result.root_object["/AcroForm"]["/Fields"]
    (widget,) = result.pages[0]["/Annots"]
    assert parent.get_object()["/Kids"] == [widget]
    assert widget.get_object().get("/Parent") == parent
    assert parent.get_object()["/FT"] == "/Btn"
    assert parent.get_object()["/T"] == "Choice"
    assert parent.get_object()["/V"] == widget.get_object()["/AS"] == "/First"
    assert widget.get_object()["/AP"]["/N"]["/First"].get_data()


def test_delete_plain_pdf_preserves_link_without_adding_form(tmp_path: Path):
    sheet = canvas.Canvas(str(tmp_path / "fields.pdf"))
    for i in range(3):
        sheet.drawString(72, 745, f"Link {i}")
        sheet.linkURL("https://example.org/", (72, 740, 152, 760))
        sheet.showPage()
    sheet.save()

    result = _first_only(tmp_path)
    assert "/AcroForm" not in result.root_object
    (link,) = result.pages[0]["/Annots"]
    assert link.get_object()["/A"]["/URI"] == "https://example.org/"
    assert link.get_object()["/Rect"] == [72, 740, 152, 760]


def _indexed_radios(root: Path, selected: int) -> PdfWriter:
    from pypdf.generic import ArrayObject, TextStringObject

    sheet = canvas.Canvas(str(root / "buttons.pdf"))
    for i in range(3):
        sheet.drawString(72, 745, f"Button {i}")
        sheet.acroForm.radio(name="Choice", value=str(i), selected=i == selected, x=72, y=690)
        sheet.showPage()
    sheet.save()
    writer = PdfWriter(clone_from=root / "buttons.pdf")
    field = writer.root_object["/AcroForm"]["/Fields"][0].get_object()
    field[NameObject("/Opt")] = ArrayObject(
        TextStringObject("Export" + name) for name in ("First", "Second", "Third")
    )
    field[NameObject("/DV")] = NameObject(f"/{selected}")
    return writer


@pytest.mark.parametrize(("selected", "state"), [(2, "/0"), (0, "/Off")])
def test_delete_radio_options_follow_surviving_widget(tmp_path: Path, selected: int, state: str):
    writer = _indexed_radios(tmp_path, selected)
    writer.write(tmp_path / "fields.pdf")
    source = (tmp_path / "fields.pdf").read_bytes()
    old = writer.pages[2]["/Annots"][0].get_object()["/AP"]
    _tools(tmp_path)["EditPdf"](
        path="fields.pdf",
        ops=[{"op": "delete", "pages": "1-2", "renumber": False}],
        save_as="third.pdf",
    )
    assert (tmp_path / "fields.pdf").read_bytes() == source
    result = PdfReader(tmp_path / "third.pdf")
    (widget,) = result.pages[0]["/Annots"]
    parent = widget.get_object()["/Parent"]
    assert parent["/Kids"] == [widget]
    assert parent["/Opt"] == ["ExportThird"]
    assert parent["/V"] == parent["/DV"] == widget.get_object()["/AS"] == state
    for mode in ("/N", "/R", "/D"):
        appearance = widget.get_object()["/AP"][mode]
        assert set(appearance) == {"/0", "/Off"}
        assert appearance["/0"].get_data() == old[mode]["/2"].get_data()
        assert appearance["/Off"].get_data() == old[mode]["/Off"].get_data()


@pytest.mark.parametrize("existing", [False, True])
def test_delete_rejects_mixed_xfa_before_publishing(tmp_path: Path, existing: bool):
    writer = _indexed_radios(tmp_path, 2)
    template = StreamObject()
    template.set_data(
        b'<template xmlns="http://www.xfa.org/schema/xfa-template/3.3/">'
        b'<subform><field name="Choice"/></subform></template>'
    )
    writer.root_object["/AcroForm"][NameObject("/XFA")] = writer._add_object(template)
    writer.write(tmp_path / "fields.pdf")
    if existing:
        _pdf(tmp_path / "third.pdf", ["Existing output"])
    before = {p.name: p.read_bytes() for p in tmp_path.glob("*.pdf")}
    with pytest.raises(ValueError, match="XFA"):
        _tools(tmp_path)["EditPdf"](
            path="fields.pdf",
            ops=[{"op": "delete", "pages": "1-2", "renumber": False}],
            save_as="third.pdf",
        )
    assert {p.name: p.read_bytes() for p in tmp_path.glob("*.pdf")} == before


def test_delete_middle_option_remaps_value_and_default_independently(tmp_path: Path):
    writer = _indexed_radios(tmp_path, 2)
    field = writer.root_object["/AcroForm"]["/Fields"][0].get_object()
    field[NameObject("/DV")] = NameObject("/1")
    writer.write(tmp_path / "fields.pdf")
    _tools(tmp_path)["EditPdf"](
        path="fields.pdf",
        ops=[{"op": "delete", "pages": "2", "renumber": False}],
        save_as="pair.pdf",
    )
    result = PdfReader(tmp_path / "pair.pdf")
    parent = result.root_object["/AcroForm"]["/Fields"][0].get_object()
    assert parent["/Opt"] == ["ExportFirst", "ExportThird"]
    assert parent["/Kids"] == [page["/Annots"][0] for page in result.pages]
    assert parent["/V"] == "/1"
    assert parent["/DV"] == "/Off"
    assert [kid.get_object()["/AS"] for kid in parent["/Kids"]] == ["/Off", "/1"]


def test_delete_named_radio_selection_keeps_supported_default(tmp_path: Path):
    sheet = canvas.Canvas(str(tmp_path / "buttons.pdf"))
    for name in ("First", "Second", "Third"):
        sheet.drawString(72, 745, name)
        sheet.acroForm.radio(name="Choice", value=name, selected=name == "Second", x=72, y=690)
        sheet.showPage()
    sheet.save()
    writer = PdfWriter(clone_from=tmp_path / "buttons.pdf")
    field = writer.root_object["/AcroForm"]["/Fields"][0].get_object()
    field[NameObject("/DV")] = NameObject("/First")
    writer.write(tmp_path / "fields.pdf")

    result = _first_only(tmp_path)
    (widget,) = result.pages[0]["/Annots"]
    parent = widget.get_object()["/Parent"]
    assert "/Opt" not in parent
    assert parent["/V"] == widget.get_object()["/AS"] == "/Off"
    assert parent["/DV"] == "/First"


def test_a_table_row_taller_than_a_page_goes_on_over_the_next(tmp_path: Path):
    words = [f"clause{n}" for n in range(3000)]
    content = f"| Term | Text |\n| --- | --- |\n| Scope | {' '.join(words)} |\n| Fee | 200 |"

    _tools(tmp_path)["WritePdf"](path="terms.pdf", content=content)

    pages = _texts(tmp_path / "terms.pdf")
    assert len(pages) > 1
    assert [w for w in " ".join(pages).split() if w.startswith("clause")] == words
    assert "200" in pages[-1]
