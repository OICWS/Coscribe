"""The app and the standalone Word reader bind edits to the same input bytes."""

from hashlib import sha256
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement
from lxml import etree

from coscribe.tools.office import docx

from .openxml import validate


def _document(path: Path) -> None:
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Header"
    p = doc.add_paragraph("Offer\t")
    p.add_run("£15").bold = True
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).merge(table.cell(1, 1)).text = "Merged"
    cell = table.cell(1, 2)
    cell.text = "Offer\t£15"
    cell.add_table(rows=1, cols=1).cell(0, 0).text = "Inner"
    doc.add_paragraph("End")
    doc.save(str(path))


def test_scoped_inspection_preserves_the_source(tmp_path: Path) -> None:
    path = tmp_path / "sample.docx"
    _document(path)
    original = path.read_bytes()
    toolkit = docx.DocxToolkit(tmp_path)
    first = docx.inspect_docx(toolkit, path.name, limit=2)
    from coscribe_docx import inspect_document

    assert first.revision == sha256(original).hexdigest()
    assert first.next_offset == 2
    second = docx.inspect_docx(toolkit, path.name, offset=first.next_offset)
    items = first.paragraphs + second.paragraphs
    assert items == inspect_document(original).paragraphs
    assert [p.text for p in items] == ["Offer\t£15", "Merged", "", "Offer\t£15", "Inner", "", "End"]
    assert items[4].place == "table 1, row 2, column 3, table 1, row 1, column 1, paragraph 1"
    assert path.read_bytes() == original
    assert [p.name for p in tmp_path.glob("*.docx")] == [path.name]
    with pytest.raises(PermissionError):
        docx.inspect_docx(docx.DocxToolkit(tmp_path / "elsewhere"), str(path))
    wrong = tmp_path / "renamed.docm"
    wrong.write_bytes(original)
    with pytest.raises(ValueError, match="docx"):
        docx.inspect_docx(toolkit, wrong.name)


def _box(path: Path) -> None:
    doc = Document()
    holder = doc.add_paragraph("Outside")
    box = OxmlElement("w:pict")
    text = OxmlElement("w:txbxContent")
    text.append(doc.add_paragraph("Inside")._p)
    vml = "{urn:schemas-microsoft-com:vml}"
    shape = etree.SubElement(box, vml + "shape", id="Box1", style="width:80pt;height:30pt")
    etree.SubElement(shape, vml + "textbox").append(text)
    holder.add_run()._r.append(box)
    doc.save(str(path))


def test_inspection_keeps_text_box_anchors_separate(tmp_path: Path) -> None:
    path = tmp_path / "box.docx"
    _box(path)
    outer, inner = docx.inspect_docx(docx.DocxToolkit(tmp_path), path.name).paragraphs
    assert outer.text == "Outside" and inner.text == "Inside"
    assert inner.place == "paragraph 1, text box 1, paragraph 1"


def test_inspected_word_structure_follows_the_schema(tmp_path: Path) -> None:
    path = tmp_path / "native.docx"
    _document(path)
    assert docx.inspect_docx(docx.DocxToolkit(tmp_path), path.name).reason is None
    box = tmp_path / "box.docx"
    _box(box)
    assert not any(validate([path, box]))
