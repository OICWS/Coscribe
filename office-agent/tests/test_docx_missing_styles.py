"""Lists, headings and tables written into a Word file that doesn't define the styles for them."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from coscribe_ooxml import assert_wml_valid
from docx import Document
from docx.oxml.ns import qn

from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.docx import toolkit

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_CONTENT = "- pens\n- paper\n\n1. order\n2. pay\n\nThen:\n\n1. unpack"


@pytest.fixture(autouse=True)
def _no_preview(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(toolkit, "render_thumbnail", lambda *a, **k: (None, "off"))
    yield


def _numbering(level: str, *, bullet: bool = False, pstyle: str = "") -> str:
    kind = "bullet" if bullet else "decimal"
    return (
        f'<w:numbering xmlns:w="{_W}"><w:abstractNum w:abstractNumId="4"><w:lvl w:ilvl="0">'
        f'<w:start w:val="3"/><w:numFmt w:val="{kind}"/>{pstyle}<w:lvlText w:val="{level}"/>'
        '<w:pPr><w:ind w:left="900" w:hanging="300"/></w:pPr></w:lvl></w:abstractNum>'
        '<w:num w:numId="7"><w:abstractNumId w:val="4"/></w:num></w:numbering>'
    )


def _document(
    path: Path, body: str = "", styles: str = "", numbering: str = "", normal: str = "Normal"
) -> Path:
    """A file as Word saves one: only the styles that were used."""
    paragraphs = body or "<w:p><w:r><w:t>Start</w:t></w:r></w:p>"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    parts = {
        "word/document.xml": f'<w:document xmlns:w="{_W}"><w:body>{paragraphs}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" '
        'w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
        "</w:body></w:document>",
        "word/styles.xml": f'<w:styles xmlns:w="{_W}"><w:style w:type="paragraph" w:default="1" '
        f'w:styleId="a"><w:name w:val="{normal}"/></w:style>{styles}</w:styles>',
    }
    if numbering:
        parts["word/numbering.xml"] = numbering
    names = {name: name.split("/")[1].split(".")[0] for name in parts}
    types = "".join(
        f'<Override PartName="/{name}" ContentType="{word}.'
        f'{"document.main" if kind == "document" else kind}+xml"/>'
        for name, kind in names.items()
    )
    links = "".join(
        f'<Relationship Id="r{i}" Type="{office}/{kind}" Target="{kind}.xml"/>'
        for i, kind in enumerate(k for k in names.values() if k != "document")
    )
    parts["[Content_Types].xml"] = (
        f'<Types xmlns="{package}/content-types"><Default Extension="rels" ContentType='
        f'"application/vnd.openxmlformats-package.relationships+xml"/>{types}</Types>'
    )
    parts["_rels/.rels"] = (
        f'<Relationships xmlns="{package}/relationships"><Relationship Id="r1" '
        f'Type="{office}/officeDocument" Target="word/document.xml"/></Relationships>'
    )
    parts["word/_rels/document.xml.rels"] = (
        f'<Relationships xmlns="{package}/relationships">{links}</Relationships>'
    )
    with ZipFile(path, "w", ZIP_DEFLATED) as out:
        for name, xml in parts.items():
            out.writestr(name, xml)
    return path


def _style(ident: str, name: str, ppr: str, extra: str = "") -> str:
    return (
        f'<w:style w:type="paragraph" w:customStyle="1" w:styleId="{ident}"><w:name '
        f'w:val="{name}"/>{extra}<w:basedOn w:val="a"/><w:pPr>{ppr}</w:pPr></w:style>'
    )


def _item(text: str, ppr: str) -> str:
    return f"<w:p><w:pPr>{ppr}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"


_IN_LIST = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="7"/></w:numPr>'


def _write(path: Path, content: str, how: str = "insert") -> Any:
    tools = {tool.__name__: tool for tool in build_document_tools(path.parent)}  # type: ignore[attr-defined]
    before = Document(str(path)).styles.element
    old = {s.get(qn("w:styleId")): s.xml for s in before.iterfind(qn("w:style"))}
    if how == "template":
        tools["WriteDocument"](path="out.docx", content=content, template_path=path.name)
        path = path.parent / "out.docx"
    else:
        place = [{"op": "insert", "after": "Start", "content": content}]
        tools["EditDocumentStructure"](
            path=path.name, operations=place, track_changes=how == "tracked"
        )
    document = Document(str(path))
    assert_wml_valid(document.element, "test")
    new = {s.style_id: s.element.xml for s in document.styles}
    assert {name: new[name] for name in old} == old
    return document


def _marker(document: Any, text: str) -> tuple[str, str, Any, str]:
    """An item's marker, kind, indent and list number, looked up as Word does."""
    paragraph = next(p for p in document.paragraphs if text in "".join(p._p.itertext()))
    sources = [paragraph._p]
    style = paragraph.style
    while style is not None:
        sources.append(style.element)
        style = style.base_style
    number = next(n for s in sources for n in s.xpath("./w:pPr/w:numPr/w:numId/@w:val"))
    numbering = document.part.numbering_part.element
    abstract = numbering.num_having_numId(int(number)).abstractNumId.val
    level = numbering.xpath(f"./w:abstractNum[@w:abstractNumId='{abstract}']/w:lvl[@w:ilvl='0']")[0]
    indent = level.xpath("./w:pPr/w:ind", namespaces={"w": _W})[0]
    return (
        level.xpath("./w:lvlText/@w:val", namespaces={"w": _W})[0],
        level.xpath("./w:numFmt/@w:val", namespaces={"w": _W})[0],
        (indent.get(qn("w:left")), indent.get(qn("w:hanging"))),
        number,
    )


@pytest.mark.parametrize("how", ["insert", "tracked", "template"])
def test_a_list_goes_into_a_document_without_list_styles(tmp_path: Path, how: str) -> None:
    document = _write(_document(tmp_path / "a.docx"), _CONTENT, how)

    assert _marker(document, "pens")[:3] == ("•", "bullet", ("360", "360"))
    assert _marker(document, "order")[:3] == ("%1.", "decimal", ("360", "360"))
    # The second numbered list starts again.
    assert _marker(document, "pay")[3] == _marker(document, "order")[3]
    assert _marker(document, "unpack")[3] != _marker(document, "order")[3]
    assert document.styles["List Bullet"].style_id == "ListBullet"


@pytest.mark.parametrize("how", ["insert", "template"])
def test_a_new_list_looks_like_the_ones_the_document_has(tmp_path: Path, how: str) -> None:
    body = "<w:p><w:r><w:t>Start</w:t></w:r></w:p>" + _item("old", _IN_LIST)
    path = _document(tmp_path / "a.docx", body, numbering=_numbering("%1)"))
    document = _write(path, _CONTENT, how)

    assert _marker(document, "order")[:3] == ("%1)", "decimal", ("900", "300"))
    assert _marker(document, "pens")[:3] == ("•", "bullet", ("900", "300"))
    if how == "insert":
        assert _marker(document, "old")[3] == "7"


@pytest.mark.parametrize(
    ("name", "aliases"),
    [("Aufzählungszeichen", ""), ("项目符号", ""), ("Firma", "List Bullet,Punkte")],
)
def test_the_documents_own_list_style_is_used(tmp_path: Path, name: str, aliases: str) -> None:
    extra = f'<w:aliases w:val="{aliases}"/>' if aliases else ""
    styles = _style("own", name, _IN_LIST, extra) + _style("two", f"{name} 2", _IN_LIST)
    path = _document(tmp_path / "a.docx", styles=styles, numbering=_numbering("–", bullet=True))
    document = _write(path, _CONTENT)

    item = next(p for p in document.paragraphs if p.text == "pens")
    assert item.style.style_id == "own"
    assert _marker(document, "pens") == ("–", "bullet", ("900", "300"), "7")


def test_a_numbered_heading_is_not_taken_for_a_list(tmp_path: Path) -> None:
    numbered = f'{_IN_LIST}<w:outlineLvl w:val="0"/>'
    body = "<w:p><w:r><w:t>Start</w:t></w:r></w:p>" + _item("Scope", numbered)
    path = _document(tmp_path / "a.docx", body, numbering=_numbering("%1."))
    document = _write(path, _CONTENT)

    assert _marker(document, "order")[2] == ("360", "360")


def test_a_list_style_without_a_marker_gets_one(tmp_path: Path) -> None:
    styles = _style("b", "List Bullet", "") + _style("n", "List Number", "")
    document = _write(_document(tmp_path / "a.docx", styles=styles), _CONTENT)

    assert next(p for p in document.paragraphs if p.text == "pens").style.style_id == "b"
    assert _marker(document, "pens")[:2] == ("•", "bullet")
    assert _marker(document, "order")[:2] == ("%1.", "decimal")
    assert _marker(document, "unpack")[3] != _marker(document, "order")[3]


def test_a_first_line_indent_in_characters_does_not_move_the_items(tmp_path: Path) -> None:
    path = _document(tmp_path / "a.docx")
    with ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts["word/styles.xml"] = parts["word/styles.xml"].replace(
        b"</w:style>",
        b'<w:pPr><w:ind w:firstLineChars="200" w:firstLine="420"/></w:pPr></w:style>',
        1,
    )
    with ZipFile(path, "w") as out:
        for name, data in parts.items():
            out.writestr(name, data)
    document = _write(path, _CONTENT)

    indent = document.styles["List Bullet"].element.xpath("./w:pPr/w:ind")[0]
    assert indent.get(qn("w:firstLineChars")) == "0"


@pytest.mark.parametrize("how", ["insert", "tracked", "template"])
def test_headings_and_a_table_go_into_a_document_without_their_styles(
    tmp_path: Path, how: str
) -> None:
    heading = _style("h", "heading 1", '<w:outlineLvl w:val="0"/>').replace(
        "</w:style>", '<w:rPr><w:color w:val="AA0000"/></w:rPr></w:style>'
    )
    path = _document(tmp_path / "a.docx", styles=heading, normal="Standard")
    document = _write(path, "## Costs\n\n| Item | Price |\n|---|---|\n| Pen | 2 |", how)

    style = document.styles["Heading 2"]
    assert style.element.xpath("./w:pPr/w:outlineLvl/@w:val") == ["1"]
    assert str(style.font.color.rgb) == "AA0000" and style.font.size.pt == 13
    assert style.base_style.name == "Standard"
    assert document.tables[0].style.name == "Table Grid"


def test_a_heading_style_under_another_name_is_used(tmp_path: Path) -> None:
    styles = _style("u", "Überschrift 2", '<w:outlineLvl w:val="1"/>')
    document = _write(_document(tmp_path / "a.docx", styles=styles), "## Costs")

    assert next(p for p in document.paragraphs if p.text == "Costs").style.style_id == "u"
    assert not any(re.match("Heading", s.name) for s in document.styles)
