"""The public API operates on immutable PDF bytes with no host or adapter."""

from collections.abc import Callable
from io import BytesIO
from typing import Any

import pytest
from coscribe_pdf import Scope, compare
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)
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


def test_footer_edit_does_not_authorize_changing_or_removing_page_actions() -> None:
    from pypdf.generic import DictionaryObject, TextStringObject

    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    action = DictionaryObject(
        {NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("f()")}
    )
    page = writer.pages[1]
    page[NameObject("/AA")] = DictionaryObject({NameObject("/O"): writer._add_object(action)})
    original = _save(writer)
    scope = Scope(pages=frozenset({2}))
    _footer(writer, 2)
    clean = compare(original, _save(writer), scope)
    assert clean.requested == ["page 2"]
    assert not clean.collateral and not clean.unverified

    action[NameObject("/JS")] = TextStringObject("g()")
    assert compare(original, _save(writer), scope).collateral == ["actions on page 2"]
    del page["/AA"]
    assert compare(original, _save(writer), scope).collateral == ["actions on page 2"]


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
    annots[0].get_object()[NameObject("/AS")] = NameObject("/Updated")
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


def test_child_value_does_not_change_parent_field() -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, TextStringObject

    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    form: Any = writer.root_object["/AcroForm"]
    kids = form["/Fields"]
    parent = DictionaryObject(
        {NameObject("/T"): TextStringObject("person"), NameObject("/Kids"): kids}
    )
    parent_ref = writer._add_object(parent)
    field = kids[0].get_object()
    field[NameObject("/Parent")] = parent_ref
    form[NameObject("/Fields")] = ArrayObject([parent_ref])
    before = _save(writer)
    field[NameObject("/V")] = TextStringObject("Grace")
    report = compare(before, _save(writer), Scope(fields=frozenset({"person.customer"})))
    assert report.requested == ["field person.customer"]
    assert not report.collateral


def test_a_field_value_edit_does_not_authorize_hiding_its_widget() -> None:
    from pypdf.generic import NumberObject, TextStringObject

    original = _document()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))
    annotations: Any = writer.pages[0]["/Annots"]
    widget = annotations[0].get_object()
    widget[NameObject("/V")] = TextStringObject("Lin")
    widget[NameObject("/F")] = NumberObject(2)
    report = compare(original, _save(writer), Scope(fields=frozenset({"customer"})))
    assert report.collateral == ["widget customer on page 1"]
    assert not report.allowed


def test_retargeting_a_named_destination_does_not_require_a_link_edit() -> None:
    from pypdf.generic import TextStringObject

    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    destination = writer.add_named_destination("chapter", 1)
    annotations: Any = writer.pages[0]["/Annots"]
    link = annotations[1].get_object()
    del link["/A"]
    link[NameObject("/Dest")] = TextStringObject("chapter")
    before = _save(writer)
    dest: Any = destination.get_object()
    dest["/D"][0] = writer.pages[2].indirect_reference
    report = compare(before, _save(writer), Scope())
    assert report.collateral == ["destination chapter"]


def test_unnamed_radio_buttons_preserve_export_order_independently_of_values() -> None:
    from pypdf.generic import ArrayObject, TextStringObject

    out = BytesIO()
    canvas = Canvas(out, invariant=1)
    for x, choice in ((80, "Red"), (120, "Blue")):
        canvas.acroForm.radio(name="color", value=choice, x=x, y=100)
    canvas.showPage()
    canvas.save()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(out.getvalue())))
    form: Any = writer.root_object["/AcroForm"]
    field = form["/Fields"][0].get_object()
    field[NameObject("/Opt")] = ArrayObject([TextStringObject("A"), TextStringObject("B")])
    before = _save(writer)
    field["/Kids"].reverse()
    assert compare(before, _save(writer), Scope()).collateral == ["field color"]


def test_form_settings_survive_an_authorized_value_change() -> None:
    from pypdf.generic import ArrayObject, TextStringObject

    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    form: Any = writer.root_object["/AcroForm"]
    form[NameObject("/CO")] = ArrayObject([form["/Fields"][0]])
    before = _save(writer)
    form["/Fields"][0].get_object()[NameObject("/V")] = TextStringObject("Lin")
    scope = Scope(fields=frozenset({"customer"}))
    assert not compare(before, _save(writer), scope).collateral
    del form["/CO"]
    assert compare(before, _save(writer), scope).collateral == ["form settings"]
    form[NameObject("/CO")] = ArrayObject([form["/Fields"][0]])
    form[NameObject("/DA")] = TextStringObject("/Helv 20 Tf")
    assert compare(before, _save(writer), scope).collateral == ["form settings"]


def test_removing_cover_transparency_group_is_not_a_footer_edit() -> None:
    from pypdf.generic import DictionaryObject

    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    writer.pages[0][NameObject("/Group")] = DictionaryObject(
        {NameObject("/S"): NameObject("/Transparency"), NameObject("/CS"): NameObject("/DeviceRGB")}
    )
    before = _save(writer)
    del writer.pages[0]["/Group"]
    _footer(writer, 2)
    report = compare(before, _save(writer), Scope(pages=frozenset({2})))
    assert report.requested == ["page 2"]
    assert report.collateral == ["page 1"]


def test_page_order_with_a_footer_edit_on_one_moved_page() -> None:
    out = BytesIO()
    canvas = Canvas(out, invariant=1)
    for title in ("Warehouse A", "Warehouse B"):
        canvas.drawString(40, 700, title)
        canvas.showPage()
    canvas.save()
    reader = PdfReader(BytesIO(out.getvalue()))

    def version(order: tuple[int, int], footers: tuple[int, ...] = ()) -> bytes:
        writer = PdfWriter()
        for index in order:
            writer.add_page(reader.pages[index])
        for n in footers:
            _footer(writer, n)
        return _save(writer)

    before = version((0, 1))
    scope = Scope(pages=frozenset({1, 2}))
    clean = compare(before, version((0, 1), (1, 2)), scope)
    assert clean.requested == ["page 1", "page 2"]
    assert not clean.collateral and not clean.unverified
    assert compare(before, version((1, 0)), scope).collateral == ["page order"]

    duplicate = compare(version((0, 0)), version((0, 0), (2,)), scope)
    assert duplicate.requested == ["page 2"]
    assert not duplicate.collateral and not duplicate.unverified

    for n in (1, 2):
        moved = version((1, 0), (n,))
        pages = PdfReader(BytesIO(moved)).pages
        assert [p.extract_text().splitlines()[0] for p in pages] == ["Warehouse B", "Warehouse A"]
        report = compare(before, moved, scope)
        assert report.unverified == ["page order"]


def test_hiding_a_layer_is_not_a_footer_edit() -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, TextStringObject

    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    layer = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/OCG"),
                NameObject("/Name"): TextStringObject("Cover"),
            }
        )
    )
    hidden = ArrayObject()
    writer.root_object[NameObject("/OCProperties")] = DictionaryObject(
        {
            NameObject("/OCGs"): ArrayObject([layer]),
            NameObject("/D"): DictionaryObject({NameObject("/OFF"): hidden}),
        }
    )
    before = _save(writer)
    _footer(writer, 2)
    scope = Scope(pages=frozenset({2}))
    assert not compare(before, _save(writer), scope).collateral
    hidden.append(layer)
    report = compare(before, _save(writer), scope)
    assert report.requested == ["page 2"]
    assert report.collateral == ["optional content"]


def test_widget_order_across_fields_is_not_a_page_edit() -> None:
    out = BytesIO()
    canvas = Canvas(out, invariant=1)
    for name, y in (("first", 200), ("second", 100)):
        canvas.acroForm.textfield(name=name, x=80, y=y)
    canvas.showPage()
    canvas.save()
    writer = PdfWriter(clone_from=PdfReader(BytesIO(out.getvalue())))
    before = _save(writer)
    _footer(writer, 1)
    writer.pages[0]["/Annots"].reverse()
    report = compare(before, _save(writer), Scope(pages=frozenset({1})))
    assert report.requested == ["page 1"]
    assert report.collateral == ["widget order on page 1"]


def test_both_footers_rewritten_with_and_without_a_page_swap() -> None:
    def version(titles: tuple[str, str], footer: str) -> bytes:
        out = BytesIO()
        canvas = Canvas(out, pagesize=(600, 800), invariant=1)
        for n, title in enumerate(titles, 1):
            canvas.drawString(40, 440, title)
            canvas.drawString(40, 20, f"{footer} {n}")
            canvas.showPage()
        canvas.save()
        data = out.getvalue()
        pages = PdfReader(BytesIO(data)).pages
        assert [tuple(page.mediabox) for page in pages] == [(0, 0, 600, 800)] * 2
        assert [page.extract_text().splitlines() for page in pages] == [
            [line for line in (title, f"{footer} {n}") if line] for n, title in enumerate(titles, 1)
        ]
        return data

    original = ("Warehouse A", "Warehouse B")
    before = version(original, "Old")
    scope = Scope(pages=frozenset({1, 2}))
    clean = compare(before, version(original, "New"), scope)
    assert clean.requested == ["page 1", "page 2"]
    assert not clean.collateral and not clean.unverified
    moved = compare(before, version(("Warehouse B", "Warehouse A"), "New"), scope)
    assert "page order" in moved.collateral + moved.unverified

    for ambiguous in (("", ""), ("Warehouse", "Warehouse")):
        report = compare(version(ambiguous, "Old"), version(ambiguous, "New"), scope)
        assert report.unverified == ["page order"]


def test_footer_does_not_authorize_changing_the_tab_order_policy() -> None:
    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    writer.pages[0][NameObject("/Tabs")] = NameObject("/R")
    before = _save(writer)
    _footer(writer, 1)
    writer.pages[0][NameObject("/Tabs")] = NameObject("/C")
    report = compare(before, _save(writer), Scope(pages=frozenset({1})))
    assert report.requested == ["page 1"]
    assert report.collateral == ["tab order on page 1"]


def test_catalog_metadata_is_distinct_from_document_info() -> None:
    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    stream = DecodedStreamObject()
    stream[NameObject("/Type")] = NameObject("/Metadata")
    stream[NameObject("/Subtype")] = NameObject("/XML")
    stream.set_data(b'<x:xmpmeta xmlns:x="adobe:ns:meta/"/>')
    writer.root_object[NameObject("/Metadata")] = writer._add_object(stream)
    before = _save(writer)
    del writer.root_object["/Metadata"]
    assert compare(before, _save(writer), Scope()).collateral == ["catalog metadata"]


def _image_page(writer: PdfWriter, color: str, transform: int = 1) -> None:
    from PIL import Image
    from pypdf.generic import DictionaryObject, NumberObject

    page = writer.add_blank_page(width=600, height=800)
    buf = BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="JPEG")
    image = DecodedStreamObject()
    image.set_data(buf.getvalue())
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(8),
            NameObject("/Height"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/Filter"): NameObject("/DCTDecode"),
            NameObject("/DecodeParms"): DictionaryObject(
                {NameObject("/ColorTransform"): NumberObject(transform)}
            ),
        }
    )
    images = DictionaryObject({NameObject("/Im0"): writer._add_object(image)})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): images})
    stream = DecodedStreamObject()
    stream.set_data(b"q 500 0 0 500 40 100 cm /Im0 Do Q")
    page[NameObject("/Contents")] = writer._add_object(stream)


def test_jpeg_color_transform_is_not_an_authorized_footer_edit() -> None:
    before = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    _image_page(before, "red")
    after = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    _image_page(after, "red", transform=0)
    _footer(after, 2)
    report = compare(_save(before), _save(after), Scope(pages=frozenset({2})))
    assert report.requested == ["page 2"]
    assert report.collateral == ["page 4"]


def test_swapped_images_with_modified_resources_have_no_order_anchors() -> None:
    from coscribe_pdf import snapshot

    before = PdfWriter()
    _image_page(before, "red")
    _image_page(before, "blue")
    after = PdfWriter()
    _image_page(after, "lightblue")
    _image_page(after, "darkred")
    original, edited = _save(before), _save(after)
    assert len({p.streams for p in snapshot(original).pages + snapshot(edited).pages}) == 1
    report = compare(original, edited, Scope(pages=frozenset({1, 2})))
    assert report.requested == ["page 1", "page 2"]
    assert report.unverified == ["page order"]


def test_link_widget_tab_sequence_is_not_a_footer_edit() -> None:
    writer = PdfWriter(clone_from=PdfReader(BytesIO(_document())))
    writer.pdf_header = "%PDF-2.0"
    page = writer.pages[0]
    page[NameObject("/Tabs")] = NameObject("/A")
    before = _save(writer)
    _footer(writer, 1)
    scope = Scope(pages=frozenset({1}))
    assert not compare(before, _save(writer), scope).collateral
    annots: Any = page["/Annots"]
    assert [a.get_object()["/Subtype"] for a in annots] == ["/Widget", "/Link"]
    annots.reverse()
    report = compare(before, _save(writer), scope)
    assert report.requested == ["page 1"]
    assert report.collateral == ["annotation order on page 1"]


def _pdf(change: Callable[[Any], None] = lambda _: None) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(200, 300)
    writer.add_attachment("a.csv", b"1")
    writer.add_attachment("b.csv", b"2")
    change(writer)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _collateral(before: bytes, after: bytes) -> list[str]:
    report = compare(before, after, Scope())
    assert report.unverified == []
    return report.collateral


def _open_action(writer: Any) -> None:
    writer.root_object[NameObject("/OpenAction")] = DictionaryObject(
        {NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("f()")}
    )


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (_open_action, ["document /OpenAction"]),
        (
            lambda w: w.root_object.update({NameObject("/Lang"): TextStringObject("en")}),
            ["document /Lang"],
        ),
        (lambda w: w.add_attachment("c.csv", b"3"), ["document /Names/EmbeddedFiles"]),
        (
            lambda w: w.pages[0].update({NameObject("/Dur"): NumberObject(5)}),
            ["other settings of page 1"],
        ),
        (lambda w: w.encrypt("", "owner", permissions_flag=4), ["document /Encrypt"]),
    ],
)
def test_a_change_to_the_document_is_named(change: Callable[[Any], None], named: list[str]) -> None:
    assert _collateral(_pdf(), _pdf(change)) == named
    assert _collateral(_pdf(change), _pdf()) == named


def test_a_number_may_be_spelled_another_way_but_not_changed() -> None:
    def box(height: Any) -> bytes:
        return _pdf(
            lambda w: w.pages[0].update(
                {
                    NameObject("/CropBox"): ArrayObject(
                        [NumberObject(0), NumberObject(0), NumberObject(200), height]
                    )
                }
            )
        )

    assert _collateral(box(NumberObject(300)), box(FloatObject("300.0"))) == []
    assert _collateral(box(FloatObject("299.12345678")), box(FloatObject("299.12346"))) == []
    assert _collateral(box(FloatObject("299.12")), box(FloatObject("299.13"))) == [
        "geometry on page 1"
    ]


def test_a_name_tree_split_into_levels_is_the_same_tree() -> None:
    def split(writer: Any) -> None:
        names = writer.root_object["/Names"]
        flat = names["/EmbeddedFiles"]["/Names"]
        leaves = [
            writer._add_object(DictionaryObject({NameObject("/Names"): ArrayObject(half)}))
            for half in (flat[2:], flat[:2])
        ]
        names[NameObject("/EmbeddedFiles")] = DictionaryObject(
            {NameObject("/Kids"): ArrayObject(leaves)}
        )

    assert _collateral(_pdf(), _pdf(split)) == []
    assert len(PdfReader(BytesIO(_pdf(split))).attachments) == 2


def test_tags_that_point_at_a_form_field_do_not_change_with_its_value() -> None:
    def tagged(value: str, title: str = "Order", tag: str = "/Form") -> bytes:
        def form(writer: Any) -> None:
            name, page = NameObject, writer.pages[0]
            field = writer._add_object(
                DictionaryObject(
                    {
                        name("/Type"): name("/Annot"),
                        name("/Subtype"): name("/Widget"),
                        name("/FT"): name("/Tx"),
                        name("/T"): TextStringObject(title),
                        name("/V"): TextStringObject(value),
                        name("/Rect"): ArrayObject([NumberObject(n) for n in (0, 0, 90, 20)]),
                    }
                )
            )
            page[name("/Annots")] = ArrayObject([field])
            root = writer.root_object
            root[name("/AcroForm")] = DictionaryObject({name("/Fields"): ArrayObject([field])})
            link = DictionaryObject({name("/Type"): name("/OBJR"), name("/Obj"): field})
            root[name("/StructTreeRoot")] = DictionaryObject(
                {name("/K"): DictionaryObject({name("/S"): name(tag), name("/K"): link})}
            )

        return _pdf(form)

    report = compare(tagged("7"), tagged("8"), Scope(fields={"Order"}))
    assert report.requested and report.collateral == []
    changed = compare(tagged("7"), tagged("7", tag="/P"), Scope(fields={"Order"}))
    assert changed.collateral == ["document /StructTreeRoot"]
