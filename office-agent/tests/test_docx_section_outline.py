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
