"""Section edits preserve the next real Word heading, independent of its display style."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from coscribe.tools.office.document_tools import build_document_tools

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _set_outline(properties: Any, value: str) -> None:
    node = OxmlElement("w:outlineLvl")
    node.set(qn("w:val"), value)
    properties.append(node)


def _texts(path: Path) -> list[str]:
    with ZipFile(path) as package:
        body = ET.fromstring(package.read("word/document.xml")).find(f"{_W}body")
        assert body is not None
        return ["".join(t.text or "" for t in p.iter(f"{_W}t")) for p in body.findall(f"{_W}p")]


def _fixture(path: Path, mode: str) -> None:
    doc = Document()
    doc.add_heading("Alpha", 1)
    doc.add_heading("Alpha child", 2)
    doc.add_paragraph("A body")
    peer = doc.add_paragraph("Bravo")
    if mode == "builtin":
        peer.style = "Heading 1"
    elif mode == "direct":
        _set_outline(peer._p.get_or_add_pPr(), "0")
    else:
        style = doc.styles.add_style("Corporate chapter", WD_STYLE_TYPE.PARAGRAPH)
        parent = doc.styles.add_style("Corporate base", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = parent
        if mode == "builtin-base":
            parent.base_style = doc.styles["Heading 1"]
        else:
            _set_outline((parent if mode == "inherited" else style).element.get_or_add_pPr(), "0")
        peer.style = style
    doc.add_paragraph("B body")
    doc.add_heading("Charlie", 1)
    doc.add_paragraph("C body")
    doc.save(path)


@pytest.mark.parametrize("mode", ["builtin", "direct", "explicit", "inherited", "builtin-base"])
@pytest.mark.parametrize("operation", ["delete", "move", "insert"])
def test_real_section_edits_preserve_custom_peers(
    tmp_path: Path, mode: str, operation: str
) -> None:
    path = tmp_path / "input.docx"
    _fixture(path, mode)
    before = hashlib.sha256(path.read_bytes()).digest()
    a, b, c = ["Alpha", "Alpha child", "A body"], ["Bravo", "B body"], ["Charlie", "C body"]
    ops, expected = {
        "delete": ({"op": "delete_section", "section": "Alpha"}, b + c),
        "move": ({"op": "move_section", "section": "Alpha", "after_section": "Charlie"}, b + c + a),
        "insert": (
            {"op": "insert", "after_section": "Alpha", "content": "Inserted"},
            a + ["Inserted"] + b + c,
        ),
    }[operation]
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditDocumentStructure")
    kwargs = {} if operation == "delete" else {"output_path": "out.docx"}
    edit(path=path.name, operations=[ops], **kwargs)
    assert _texts(tmp_path / kwargs.get("output_path", path.name)) == expected
    if kwargs:
        assert hashlib.sha256(path.read_bytes()).digest() == before


@pytest.mark.parametrize("direct", [True, False])
def test_explicit_body_level_overrides_inherited_heading(tmp_path: Path, direct: bool) -> None:
    path = tmp_path / "input.docx"
    doc = Document()
    doc.add_heading("Alpha", 1)
    style = doc.styles.add_style("Not a heading", WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = doc.styles["Heading 1"]
    paragraph = doc.add_paragraph("Actually body", style)
    _set_outline((paragraph._p if direct else style.element).get_or_add_pPr(), "9")
    doc.add_heading("Bravo", 1)
    doc.save(path)
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditDocumentStructure")
    edit(path=path.name, operations=[{"op": "delete_section", "section": "Alpha"}])
    assert _texts(path) == ["Bravo"]


@pytest.mark.parametrize("problem", ["bad-level", "missing-base", "cycle", "conflicting-levels"])
def test_uncertain_section_boundary_leaves_original_untouched(tmp_path: Path, problem: str) -> None:
    path = tmp_path / "input.docx"
    doc = Document()
    doc.add_heading("Alpha", 1)
    style = doc.styles.add_style("Unclear boundary", WD_STYLE_TYPE.PARAGRAPH)
    if problem in ("bad-level", "conflicting-levels"):
        props = style.element.get_or_add_pPr()
        _set_outline(props, "10" if problem == "bad-level" else "0")
        if problem == "conflicting-levels":
            _set_outline(props, "1")
    else:
        style.base_style = style
        if problem == "missing-base":
            style.element.basedOn.set(qn("w:val"), "MissingStyle")
    doc.add_paragraph("Bravo", style)
    doc.add_paragraph("Keep")
    doc.save(path)
    before = hashlib.sha256(path.read_bytes()).digest()
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditDocumentStructure")
    with pytest.raises(ValueError, match="outline"):
        edit(path=path.name, operations=[{"op": "delete_section", "section": "Alpha"}])
    assert hashlib.sha256(path.read_bytes()).digest() == before


def test_table_heading_is_not_a_peer_and_page_section_break_still_refuses(tmp_path: Path) -> None:
    path = tmp_path / "input.docx"
    doc = Document()
    doc.add_heading("Alpha", 1)
    cell = doc.add_table(1, 1).cell(0, 0)
    cell.paragraphs[0].style = "Heading 1"
    cell.paragraphs[0].add_run("not a body-level peer")
    doc.add_section()
    doc.add_heading("Bravo", 1)
    doc.save(path)
    before = hashlib.sha256(path.read_bytes()).digest()
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditDocumentStructure")
    with pytest.raises(ValueError, match="section break"):
        edit(path=path.name, operations=[{"op": "delete_section", "section": "Alpha"}])
    assert hashlib.sha256(path.read_bytes()).digest() == before


def test_unrelated_paragraph_insert_does_not_need_a_complete_outline(tmp_path: Path) -> None:
    path = tmp_path / "input.docx"
    _fixture(path, "explicit")
    doc = Document(path)
    style = doc.styles.add_style("Unknown outline", WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = style
    doc.add_paragraph("Other text", style)
    doc.save(path)
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditDocumentStructure")
    edit(path=path.name, operations=[{"op": "insert", "after": "A body", "content": "Note"}])
    assert _texts(path)[2:5] == ["A body", "Note", "Bravo"]


def _control(*blocks: Any) -> Any:
    control = OxmlElement("w:sdt")
    properties = OxmlElement("w:sdtPr")
    properties.append(OxmlElement("w:richText"))
    control.append(properties)
    content = OxmlElement("w:sdtContent")
    control.append(content)
    content.extend(blocks)
    return control


def _inside_control(path: Path, kind: str) -> None:
    doc = Document()
    doc.add_heading("Alpha", 2)
    doc.add_paragraph("A body")
    paragraph = doc.add_paragraph("Bravo")
    body = doc.add_paragraph("B body")
    control = _control(paragraph._p, body._p)
    if kind in {"builtin", "nested", "wrapped", "higher", "outside", "toc"}:
        paragraph.style = "Heading 1" if kind == "higher" else "Heading 2"

    elif kind == "direct":
        _set_outline(paragraph._p.get_or_add_pPr(), "1")
    elif kind == "lower":
        paragraph.style = "Heading 3"
    elif kind in {"custom", "ambiguous"}:
        style = doc.styles.add_style("Custom title", WD_STYLE_TYPE.PARAGRAPH)
        if kind == "custom":
            style.base_style = doc.styles["Heading 2"]
        else:
            style.base_style = style
        paragraph.style = style
    elif kind == "table-only":
        tbl = doc.add_table(1, 1)
        p = tbl.cell(0, 0).paragraphs[0]
        p.style = "Heading 1"
        p.add_run("Heading inside table")
        control.find(qn("w:sdtContent")).append(tbl._tbl)
    if kind == "toc":
        text = paragraph.runs[0]._r
        for field_status in ("begin", "TOC", "separate"):
            run = OxmlElement("w:r")
            if field_status == "TOC":
                node = OxmlElement("w:instrText")
                node.text = " TOC "
            else:
                node = OxmlElement("w:fldChar")
                node.set(qn("w:fldCharType"), field_status)
            run.append(node)
            text.addprevious(run)
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        paragraph.add_run()._r.append(end)
    if kind == "nested":
        control = _control(control)
    if kind == "wrapped":
        custom = OxmlElement("w:customXml")
        custom.set(qn("w:element"), "example")
        custom.append(control)
        control = custom
    if kind == "outside":
        doc.add_heading("Charlie", 2)
        doc.add_paragraph("C body")._p.addnext(control)
    else:
        doc.paragraphs[-1]._p.addnext(control)
        doc.add_heading("Charlie", 2)
        doc.add_paragraph("C body")
    doc.save(path)


def _content_texts(path: Path) -> list[str]:
    with ZipFile(path) as package:
        body = ET.fromstring(package.read("word/document.xml")).find(f"{_W}body")
        assert body is not None
        return ["".join(t.text or "" for t in p.iter(f"{_W}t")) for p in body.iter(f"{_W}p")]


@pytest.mark.parametrize(
    "kind", ["builtin", "custom", "direct", "higher", "nested", "wrapped", "ambiguous"]
)
@pytest.mark.parametrize("operation", ["delete_section", "move_section", "insert"])
@pytest.mark.parametrize("save_as", [False, True])
def test_crossing_a_hidden_section_boundary_refuses_without_writing(
    tmp_path: Path, kind: str, operation: str, save_as: bool
) -> None:
    path = tmp_path / "input.docx"
    _inside_control(path, kind)
    before = hashlib.sha256(path.read_bytes()).digest()
    ops = {
        "delete_section": {"op": operation, "section": "Alpha"},
        "move_section": {"op": operation, "section": "Alpha", "after_section": "Charlie"},
        "insert": {"op": operation, "after_section": "Alpha", "content": "Note"},
    }[operation]
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditDocumentStructure")
    kwargs = {"output_path": "output.docx"} if save_as else {}
    with pytest.raises(ValueError, match="content control"):
        edit(path=path.name, operations=[ops], **kwargs)
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert not (tmp_path / "output.docx").exists()


@pytest.mark.parametrize("kind", ["body", "lower", "table-only", "toc", "outside"])
@pytest.mark.parametrize("operation", ["delete_section", "move_section", "insert"])
def test_content_control_without_a_crossed_peer_keeps_section_usable(
    tmp_path: Path, kind: str, operation: str
) -> None:
    path = tmp_path / "input.docx"
    _inside_control(path, kind)
    original = _content_texts(path)
    boundary = 2 if kind == "outside" else original.index("Charlie")
    section, rest = original[:boundary], original[boundary:]
    anchor = rest.index("C body") + 1
    moved = rest[:anchor] + section + rest[anchor:]
    ops, expected = {
        "delete_section": ({"op": operation, "section": "Alpha"}, rest),
        "move_section": ({"op": operation, "section": "Alpha", "after": "C body"}, moved),
        "insert": (
            {"op": operation, "after_section": "Alpha", "content": "Note"},
            section + ["Note"] + rest,
        ),
    }[operation]
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditDocumentStructure")
    edit(path=path.name, operations=[ops])
    assert _content_texts(path) == expected
