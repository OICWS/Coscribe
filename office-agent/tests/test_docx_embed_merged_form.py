"""One physical label and answer may occupy several grid rows in a Word form."""

from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml.ns import qn
from lxml import etree

from coscribe.tools.office.document_tools import build_document_tools


def _form(root: Path, label_merged: bool, answer_merged: bool, repeat: bool):
    doc = Document()
    doc.add_paragraph("Application.")
    table = doc.add_table(rows=2, cols=3)
    if label_merged:
        table.cell(0, 0).merge(table.cell(1, 0))
    if answer_merged:
        table.cell(0, 1).merge(table.cell(1, 1))
    table.cell(0, 0).text = "Evidence"
    if not label_merged:
        table.cell(1, 0).text = "Evidence" if repeat else "Notes"
    table.cell(0, 2).text = "Analyst"
    table.cell(1, 2).text = "Approver"
    path = root / "application.docx"
    doc.save(path)
    attachment = root / "estimate.txt"
    attachment.write_text("Quarterly estimate: 90.", encoding="utf-8")
    tools = {t.__name__: t for t in build_document_tools(root)}
    return path, attachment, tools["EmbedDocumentFile"]


@pytest.mark.parametrize("merged", [True, False])
def test_one_physical_label_and_answer_get_one_attachment(tmp_path: Path, merged: bool):
    path, attachment, embed = _form(tmp_path, merged, merged, False)
    payload = attachment.read_bytes()
    with ZipFile(path) as parts:
        before = etree.fromstring(parts.read("word/document.xml"))
    result = embed(path=path.name, file_path=attachment.name, in_cell_beside="Evidence")
    assert result["embedded"] == attachment.name
    assert attachment.read_bytes() == payload
    with ZipFile(path) as parts:
        after = etree.fromstring(parts.read("word/document.xml"))
        assert [p for p in parts.namelist() if p.startswith("word/embeddings/")] == [
            "word/embeddings/oleObject1.bin"
        ]
        assert payload in parts.read("word/embeddings/oleObject1.bin")
    first = next(after.iter(qn("w:tr")))
    answer = first.findall(qn("w:tc"))[1]
    assert len(list(after.iter(qn("w:object")))) == len(list(answer.iter(qn("w:object")))) == 1

    def values(root, tag):
        return [(node.text, node.get(qn("w:val"))) for node in root.iter(qn(tag))]

    for tag in ("w:t", "w:vMerge"):
        assert values(after, tag) == values(before, tag)


@pytest.mark.parametrize(
    ("label_merged", "answer_merged"), [(True, False), (False, True), (False, False)]
)
def test_distinct_labels_or_destinations_remain_ambiguous(tmp_path, label_merged, answer_merged):
    path, attachment, embed = _form(tmp_path, label_merged, answer_merged, True)
    source, payload = path.read_bytes(), attachment.read_bytes()
    with pytest.raises(ValueError, match="2 table cells"):
        embed(path=path.name, file_path=attachment.name, in_cell_beside="Evidence")
    assert path.read_bytes() == source
    assert attachment.read_bytes() == payload
