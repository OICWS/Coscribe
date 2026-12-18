"""Single-file publication of existing Word files through the public tools."""

from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.document import Document as WordDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image

from coscribe.tools.office.docx import DocxToolkit, _designs, build_docx_tools, toolkit

_CASES = {
    "EditDocumentStructure": {
        "operations": [{"op": "insert", "after": "Keep this", "content": "# After"}]
    },
    "AddDocumentChart": {"chart_type": "bar", "data": "| A | B |\n| --- | --- |\n| X | 8 |"},
    "AddDocumentImage": {"image_path": "picture.png"},
    "EmbedDocumentFile": {"file_path": "notice.txt"},
    "AcceptTrackedChanges": {"author": "Ana"},
    "RejectTrackedChanges": {"author": "Ana"},
    "EditDocumentReview": {"operations": [{"op": "accept", "change": "10"}]},
    "InsertWordDesign": {"gallery": "footer", "name": "Report"},
}


@pytest.fixture
def report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "report.docx"
    doc = Document()
    p = doc.add_paragraph("Draft")
    for number, author in (("10", "Ana"), ("11", "Ben")):
        ins = OxmlElement("w:ins")
        ins.set(qn("w:author"), author)
        ins.set(qn("w:id"), number)
        ins.append(p.add_run(author)._r)
        p._p.append(ins)
    doc.add_section().header.is_linked_to_previous = False
    doc.sections[1].header.paragraphs[0].text = "Protected"
    doc.add_paragraph("Keep this")
    doc.save(path)
    Image.new("RGB", (10, 10)).save(tmp_path / "picture.png")
    (tmp_path / "notice.txt").write_text("Reminder", encoding="utf-8")

    def insert(work: Path, *args: Any) -> list[str]:
        design = Document(work)
        design.sections[0].footer.paragraphs[0].text = "Report"
        design.save(work)
        return []

    monkeypatch.setattr(_designs, "word_installed", lambda: True)
    monkeypatch.setattr(_designs, "insert_design", insert)
    return path


def _call(report: Path, name: str, **kwargs: Any) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_docx_tools(DocxToolkit(report.parent))}
    return tools[name](path=report.name, **_CASES[name], **kwargs)


@pytest.mark.parametrize("name", _CASES)
def test_existing_word_file_gets_a_receipt(report: Path, name: str) -> None:
    receipt = _call(report, name)["receipt"]
    assert receipt["requested"] and receipt["collateral"] == []
    assert isinstance(receipt["allowed_consequences"], list)
    reopened = Document(report)
    assert reopened.sections[1].header.paragraphs[0].text == "Protected"
    pending = reopened.element.xpath(".//w:ins/@w:id")
    if name in {"AcceptTrackedChanges", "RejectTrackedChanges", "EditDocumentReview"}:
        assert pending == ["11"]
        assert receipt["requested"] == ["revision ins 10"]
    else:
        assert pending == ["10", "11"]


@pytest.mark.parametrize("name", _CASES)
def test_collateral_refused_byte_identical(
    report: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = report.read_bytes()
    save = WordDocument.save

    def damage(doc: WordDocument, target: Any) -> None:
        if name in {"AcceptTrackedChanges", "RejectTrackedChanges", "EditDocumentReview"}:
            other = doc.element.xpath(".//w:ins[@w:id='11']")[0]
            other.getparent().remove(other)
        elif name in {"AddDocumentChart", "EmbedDocumentFile"}:
            doc.styles["Normal"].font.bold = True
        else:
            doc.sections[1].header.paragraphs[0].text = "Collateral"
        save(doc, target)

    edit = toolkit.edit_review

    def damaged_review(*args: Any) -> Any:
        candidate, done = edit(*args)
        out = BytesIO()
        damage(Document(BytesIO(candidate)), out)
        return out.getvalue(), done

    monkeypatch.setattr(WordDocument, "save", damage)
    monkeypatch.setattr(toolkit, "edit_review", damaged_review)
    with pytest.raises(ValueError, match="collateral"):
        _call(report, name)
    assert report.read_bytes() == original
    assert not list(report.parent.glob(".coscribe-*"))


@pytest.mark.parametrize("copy", [True, False])
def test_source_changed_while_saving_structure(
    report: Path, monkeypatch: pytest.MonkeyPatch, copy: bool
) -> None:
    peer = Document()
    peer.add_paragraph("Newer copy")
    data = BytesIO()
    peer.save(data)
    save = WordDocument.save

    def concurrent(doc: WordDocument, target: Any) -> None:
        save(doc, target)
        report.write_bytes(data.getvalue())

    monkeypatch.setattr(WordDocument, "save", concurrent)
    with pytest.raises(ValueError, match="changed"):
        _call(report, "EditDocumentStructure", output_path="new.docx" if copy else "")
    assert report.read_bytes() == data.getvalue()
    assert not report.with_name("new.docx").exists()


def test_unplanned_image_relationship_is_not_a_consequence(
    report: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    original = report.read_bytes()
    save = WordDocument.save

    def extra_link(doc: WordDocument, target: Any) -> None:
        doc.part.relate_to("https://example.org/other.png", RT.IMAGE, is_external=True)
        save(doc, target)

    monkeypatch.setattr(WordDocument, "save", extra_link)
    with pytest.raises(ValueError, match="collateral.*relationship"):
        _call(report, "AddDocumentImage")
    assert report.read_bytes() == original


def test_no_matching_author_preserves_pending_revisions(report: Path) -> None:
    result = DocxToolkit(report.parent).reject_docx_tracked_changes(report.name, "Cy")
    assert result["rejected"] == 0
    assert result["receipt"]["requested"] == []
    assert Document(report).element.xpath(".//w:ins/@w:id") == ["10", "11"]


def test_gallery_insert_preserves_later_paragraphs_after_renumbering(
    report: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def insert(work: Path, *args: Any) -> list[str]:
        doc = Document(work)
        doc.paragraphs[0].insert_paragraph_before("Contents")
        doc.save(work)
        return []

    monkeypatch.setattr(_designs, "insert_design", insert)
    result = DocxToolkit(report.parent).insert_word_design(report.name, "cover_page", "Report")
    assert "body structure" in result["receipt"]["requested"]
    assert Document(report).paragraphs[-1].text == "Keep this"
