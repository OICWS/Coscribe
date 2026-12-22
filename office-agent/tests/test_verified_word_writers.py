"""Single-file publication of existing Word files through the public tools."""

import json
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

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
    return tools[name](path=report.name, **_CASES.get(name, {}), **kwargs)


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


def test_comment_can_split_a_pending_insertion_without_settling_it(report: Path) -> None:
    tool = DocxToolkit(report.parent)
    result = tool.edit_docx_review(report.name, [{"op": "comment", "on": "na", "text": "Check"}])
    assert result["receipt"]["collateral"] == []
    assert "revision ins 10" in result["receipt"]["allowed_consequences"]
    review = tool.read_docx_review(report.name)
    assert review["comments"][0]["anchor"] == "na"
    assert [(c["id"], c["text"]) for c in review["changes"]] == [("10", "Ana"), ("11", "Ben")]


@pytest.mark.parametrize("fault", ["text", "settle"])
def test_comment_does_not_authorize_rewriting_its_insertion(
    report: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    original = report.read_bytes()
    edit = toolkit.edit_review

    def damage(*args: Any) -> Any:
        candidate, done = edit(*args)
        doc = Document(BytesIO(candidate))
        insertion = doc.element.xpath(".//w:ins[@w:id='10']")[0]
        if fault == "text":
            insertion.find(".//" + qn("w:t")).text = "changed"
        else:
            insertion.getparent().remove(insertion)
        out = BytesIO()
        doc.save(out)
        return out.getvalue(), done

    monkeypatch.setattr(toolkit, "edit_review", damage)
    with pytest.raises(ValueError, match="collateral"):
        DocxToolkit(report.parent).edit_docx_review(
            report.name, [{"op": "comment", "on": "na", "text": "Check"}]
        )
    assert report.read_bytes() == original


@pytest.mark.parametrize("fault", ["none", "extra", "redirect"])
def test_structure_insertion_binds_the_planned_hyperlink(
    report: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    original = report.read_bytes()
    save = WordDocument.save

    def serialize(doc: WordDocument, target: Any) -> None:
        url = "https://example.org/unrequested"
        if fault == "extra":
            doc.part.relate_to(url, RT.HYPERLINK, is_external=True)
        elif fault == "redirect":
            rid = doc.element.xpath(".//w:hyperlink/@r:id")[0]
            doc.part.rels.add_relationship(RT.HYPERLINK, url, rid, is_external=True)
        save(doc, target)

    monkeypatch.setattr(WordDocument, "save", serialize)
    operation = {
        "op": "insert",
        "after": "Keep this",
        "content": "[Reference](https://example.com)",
    }
    tool = DocxToolkit(report.parent)
    if fault != "none":
        with pytest.raises(ValueError, match="collateral.*relationship"):
            tool.edit_docx_structure(report.name, [operation])
        assert report.read_bytes() == original
        return
    receipt = tool.edit_docx_structure(report.name, [operation])["receipt"]
    doc = Document(report)
    rid = doc.element.xpath(".//w:hyperlink/@r:id")[0]
    assert doc.paragraphs[-1].hyperlinks[0].url == "https://example.com"
    assert f"relationship {rid}" in receipt["allowed_consequences"]
    assert receipt["collateral"] == []


@pytest.fixture
def paragraph_marks(report: Path) -> Path:
    from coscribe.tools.office.docx._xml import _ChangeIdCounter, _mark_paragraph_deleted

    doc = Document(report)
    _mark_paragraph_deleted(doc.paragraphs[-1]._p, "Ana", _ChangeIdCounter(12))
    properties = OxmlElement("w:rPr")
    insertion = OxmlElement("w:ins")
    insertion.set(qn("w:id"), "14")
    insertion.set(qn("w:author"), "Ben")
    properties.append(insertion)
    doc.paragraphs[0]._p.get_or_add_pPr().append(properties)
    doc.save(report)
    return report


@pytest.mark.parametrize("op", ["accept_all", "reject_all"])
def test_review_all_settles_only_listed_text_changes(paragraph_marks: Path, op: str) -> None:
    report = paragraph_marks
    tool = DocxToolkit(report.parent)
    result = tool.edit_docx_review(report.name, [{"op": op}])
    saved = Document(report)
    assert saved.element.xpath(".//w:pPr/w:rPr/w:del/@w:id") == ["12"]
    assert saved.element.xpath(".//w:pPr/w:rPr/w:ins/@w:id") == ["14"]
    assert result["receipt"]["requested"] == [
        "revision del 13",
        "revision ins 10",
        "revision ins 11",
    ]
    assert result["changes_left"] == 0
    assert result["done"] == [("accepted" if op == "accept_all" else "rejected") + " 3 changes"]
    assert tool.read_docx_review(report.name)["other_changes"] == 2
    assert saved.paragraphs[0].text == ("DraftAnaBen" if op == "accept_all" else "Draft")
    assert saved.paragraphs[-1].text == ("" if op == "accept_all" else "Keep this")


def test_review_all_refuses_lost_paragraph_mark(
    paragraph_marks: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = paragraph_marks.read_bytes()
    edit = toolkit.edit_review

    def damage(*args: Any) -> Any:
        candidate, done = edit(*args)
        doc = Document(BytesIO(candidate))
        mark = doc.element.xpath(".//w:pPr/w:rPr/w:del")[0]
        mark.getparent().remove(mark)
        out = BytesIO()
        doc.save(out)
        return out.getvalue(), done

    monkeypatch.setattr(toolkit, "edit_review", damage)
    with pytest.raises(ValueError, match="collateral.*revision del 12"):
        DocxToolkit(paragraph_marks.parent).edit_docx_review(
            paragraph_marks.name, [{"op": "accept_all"}]
        )
    assert paragraph_marks.read_bytes() == original


def test_insert_design_sends_staged_footer_and_reports_unfilled_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    staged = tmp_path / "staged.docx"
    Document().save(staged)
    fields = {"Title": "Report", "Client": "Reader"}

    def run_job(
        program: str, script: str, env: dict[str, str], timeout: float, action: str
    ) -> None:
        assert program == "Word.Application"
        assert env["COSCRIBE_GALLERY"] == "4"
        assert env["COSCRIBE_PLACE"] == "footer-replace"
        assert env["COSCRIBE_SOURCE"] == str(staged.resolve())
        assert env["COSCRIBE_NAME"] == "Annual"
        assert json.loads(env["COSCRIBE_FIELDS"]) == fields
        Path(env["COSCRIBE_TARGET"]).write_text('["TITLE"]', encoding="utf-8")

    monkeypatch.setattr(_designs._office_com, "run_job", run_job)
    missing = _designs.insert_design(staged, "footer", "Annual", "", fields, tmp_path)
    assert missing == ["Client"]


def test_a_leftover_part_is_named_and_does_not_stop_the_edit(report: Path) -> None:
    with ZipFile(report, "a") as package:
        package.writestr("customXml/item9.xml", "<old/>")
    result = _call(report, "ReplaceDocumentText", find="Keep this", replace="Keep that")
    assert result["receipt"]["not_kept"] == ["unlinked part customXml/item9.xml"]
    assert result["receipt"]["collateral"] == []


def test_a_lost_setting_stops_the_save(report: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = report.read_bytes()
    save = WordDocument.save

    def lossy(self: WordDocument, target: Any) -> None:
        settings = self.settings.element
        settings.remove(settings.find(qn("w:zoom")))
        save(self, target)

    monkeypatch.setattr(WordDocument, "save", lossy)
    with pytest.raises(ValueError, match="collateral changes to setting zoom"):
        _call(report, "ReplaceDocumentText", find="Keep this", replace="Keep that")
    assert report.read_bytes() == original
