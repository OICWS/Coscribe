"""What the map of a paragraph's characters says is on the page, and where it is."""

from __future__ import annotations

from typing import Any

import pytest
from coscribe_docx import fields_into, read_paragraph, shown_text
from lxml import etree

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _parse(xml: str) -> Any:
    return etree.fromstring(f'<w:body xmlns:w="{_W}">{xml}</w:body>')[0]


def _paragraph(content: str) -> Any:
    return _parse(f"<w:p>{content}</w:p>")


def _run(content: str) -> str:
    return f"<w:r>{content}</w:r>"


def _mark(kind: str) -> str:
    return _run(f'<w:fldChar w:fldCharType="{kind}"/>')


@pytest.mark.parametrize(
    ("content", "text"),
    [
        (_run("<w:t>a</w:t><w:tab/><w:t>b</w:t><w:br/><w:t>c</w:t><w:cr/>"), "a\tb\nc\n"),
        (_run("<w:t>a</w:t><w:noBreakHyphen/><w:t>b</w:t><w:softHyphen/>"), "a\u2011b\u00ad"),
        ("<w:pPr><w:tabs><w:tab/></w:tabs></w:pPr>" + _run("<w:t>a</w:t>"), "a"),
        (f"<w:ins>{_run('<w:t>a</w:t>')}</w:ins><w:del>{_run('<w:t>b</w:t>')}</w:del>", "a"),
        (f"<w:moveFrom>{_run('<w:t>a</w:t>')}</w:moveFrom>", ""),
        (
            f"<w:hyperlink><w:ins>{_run('<w:t>a</w:t>')}</w:ins></w:hyperlink>"
            f"<w:fldSimple>{_run('<w:t>b</w:t>')}</w:fldSimple>"
            f"<w:sdt><w:sdtPr/><w:sdtContent>{_run('<w:t>c</w:t>')}</w:sdtContent></w:sdt>",
            "abc",
        ),
        (
            # A field inside another one's instruction: only the outer result is on the page.
            _mark("begin")
            + _run("<w:instrText>IF </w:instrText>")
            + _mark("begin")
            + _mark("separate")
            + _run("<w:t>hidden</w:t>")
            + _mark("end")
            + _mark("separate")
            + _run("<w:t>shown</w:t>")
            + _mark("end"),
            "shown",
        ),
        (
            _run("<w:t>a</w:t><w:pict><w:p><w:r><w:t>box</w:t></w:r></w:p></w:pict><w:t>b</w:t>"),
            "ab",
        ),
    ],
)
def test_the_text_is_what_a_reader_sees(content: str, text: str) -> None:
    assert read_paragraph(_paragraph(content)).text == text


def test_each_character_knows_its_place_and_what_holds_it() -> None:
    paragraph = _paragraph(
        _run("<w:t>ab</w:t><w:pict/>")
        + _mark("begin")
        + _mark("separate")
        + _run("<w:t>c</w:t>")
        + _mark("end")
        + f"<w:fldSimple>{_run('<w:t>d</w:t>')}</w:fldSimple>"
    )

    read = read_paragraph(paragraph)

    assert [c.offset for c in read.characters] == [0, 1, 0, 0]
    assert [bool(c.fixed) for c in read.characters] == [False, False, True, True]
    begin = read.characters[2].field
    assert read.field_ends[begin].getparent() is paragraph[4]
    assert [(o.at, etree.QName(o.element).localname) for o in read.objects] == [
        (2, "pict"),
        (2, "fldChar"),
        (2, "fldChar"),
        (3, "fldChar"),
    ]


@pytest.mark.parametrize(
    ("instruction", "fixed"),
    [
        (' HYPERLINK "https://example.org" ', False),
        (" FORMTEXT ", False),
        (" AUTHOR ", True),
        ("", True),
    ],
)
def test_a_field_whose_text_a_person_types_is_not_fixed(instruction: str, fixed: bool) -> None:
    paragraph = _paragraph(
        _mark("begin")
        + _run(f"<w:instrText>{instruction[:4]}</w:instrText>")
        + _run(f"<w:instrText>{instruction[4:]}</w:instrText>")
        + _mark("separate")
        + _run("<w:t>a</w:t>")
        + _mark("end")
        + _run("<w:t>b</w:t>")
    )
    assert [bool(c.fixed) for c in read_paragraph(paragraph).characters] == [fixed, False]


def test_a_cells_text_is_its_own() -> None:
    def cell(content: str) -> str:
        return f"<w:tc>{content}</w:tc>"

    p = "<w:p><w:r><w:t>{}</w:t></w:r></w:p>".format
    outer = _parse(
        f"<w:tbl><w:tr>{cell(p('a') + '<w:tbl><w:tr>' + cell(p('x')) + '</w:tr></w:tbl>' + p('b'))}"
        "</w:tr></w:tbl>"
    )
    assert shown_text(next(outer.iter(f"{{{_W}}}tc"))) == "a\nb"


def test_a_field_reaches_the_paragraphs_up_to_its_end() -> None:
    body = _parse(
        "<w:sdt>"
        + "".join(
            f"<w:p>{content}</w:p>"
            for content in (
                _mark("begin") + _run("<w:instrText> QUOTE x </w:instrText>") + _mark("separate"),
                _run("<w:t>a</w:t>"),
                _run("<w:t>b</w:t>") + _mark("end") + _run("<w:t>c</w:t>"),
                _mark("begin") + _mark("separate"),
                _run("<w:t>d</w:t>"),
            )
        )
        + "</w:sdt>"
    )
    into = fields_into(body)

    read = [read_paragraph(p, into.get(p, ())) for p in body]

    assert [[(c.text, bool(c.fixed)) for c in p.characters] for p in read] == [
        [],
        [("a", True)],
        [("b", True), ("c", False)],
        [],
        [("d", False)],  # the last field never ends
    ]
