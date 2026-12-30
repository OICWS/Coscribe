"""Joining tables must not remove the destination of a link elsewhere in the document."""

from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from coscribe.tools.office.document_tools import build_document_tools


def _node(tag: str, **attributes: str) -> Any:
    node = OxmlElement(f"w:{tag}")
    for name, value in attributes.items():
        node.set(qn(f"w:{name}"), value)
    return node


def _form(path: Path, position: str) -> None:
    doc = Document()
    intro = doc.add_paragraph("Jump to ")
    link = _node("hyperlink", anchor="PaymentTerms")
    link.append(intro.add_run("payment terms")._r)
    intro._p.append(link)
    first = doc.add_table(rows=1, cols=1).cell(0, 0)
    first.text = "Fees"
    gap = doc.add_paragraph(" ")
    second = doc.add_table(rows=1, cols=1).cell(0, 0)
    second.text = "Payment due in 30 days."
    tail = doc.add_paragraph("Footer text to retain.")
    start = _node("bookmarkStart", id="16", name="PaymentTerms")
    end = _node("bookmarkEnd", id="16")
    if position == "point":
        gap._p.append(start)
        gap._p.append(end)
    elif position == "start":
        gap._p.append(start)
        second.paragraphs[0]._p.append(end)
    elif position == "end":
        first.paragraphs[0].runs[0]._r.addprevious(start)
        gap._p.append(end)
    else:
        tail.runs[0]._r.addprevious(start)
        tail._p.append(end)
    doc.save(path)


def _xml(path: Path) -> Any:
    with ZipFile(path) as parts:
        return etree.fromstring(parts.read("word/document.xml"))


@pytest.mark.parametrize("position", ["point", "start", "end"])
@pytest.mark.parametrize("out", ["", "joined.docx"])
def test_join_refuses_to_delete_a_bookmark_from_the_separator(tmp_path, position, out):
    src = tmp_path / "fees.docx"
    _form(src, position)
    original = src.read_bytes()
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}
    with pytest.raises(ValueError, match="bookmark"):
        tools["EditDocumentStructure"](
            path=src.name, output_path=out, operations=[{"op": "join_tables", "table": "Fees"}]
        )
    assert src.read_bytes() == original
    assert not (tmp_path / "joined.docx").exists()
    for view in ("structure", "text"):
        assert "join_tables" not in tools["ReadDocument"](path=src.name, view=view)


def test_an_unmarked_separator_joins_without_breaking_another_link(tmp_path):
    src = tmp_path / "fees.docx"
    _form(src, "outside")
    original = src.read_bytes()
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}
    assert "join_tables" in tools["ReadDocument"](path=src.name, view="structure")
    tools["EditDocumentStructure"](
        path=src.name,
        output_path="joined.docx",
        operations=[{"op": "join_tables", "table": "Fees"}],
    )
    saved = _xml(tmp_path / "joined.docx")
    bookmark = next(saved.iter(qn("w:bookmarkStart")))
    link = next(saved.iter(qn("w:hyperlink")))
    assert link.get(qn("w:anchor")) == bookmark.get(qn("w:name")) == "PaymentTerms"
    assert bookmark.getparent().findtext(".//" + qn("w:t")) == "Footer text to retain."
    assert next(saved.iter(qn("w:bookmarkEnd"))).get(qn("w:id")) == bookmark.get(qn("w:id"))
    assert [t.text for t in saved.iter(qn("w:t"))] == [
        "Jump to ",
        "payment terms",
        "Fees",
        "Payment due in 30 days.",
        "Footer text to retain.",
    ]
    assert len(list(saved.iter(qn("w:tbl")))) == 1
    assert src.read_bytes() == original
