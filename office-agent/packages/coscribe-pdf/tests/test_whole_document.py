"""Settings of the whole document and of a page are compared, however a writer spells them."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
from typing import Any

import pytest
from coscribe_pdf import Scope, compare
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)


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
