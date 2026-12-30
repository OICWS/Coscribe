import hashlib
from pathlib import Path

import pytest
from docx import Document
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from coscribe.tools.office.docx import REVISION_KINDS
from coscribe.web import word_preview

from .helpers import FakeToolCallingChatModel, _client_lg


@pytest.mark.parametrize("revision_kind", [None, "ins", "del", "moveFrom", "moveTo"])
def test_preview_reports_tracked_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, revision_kind: str | None
) -> None:
    def build_preview_converter(folder: Path, *, state_dir: Path):
        def convert(path: str, to_format: str, output_path: str) -> None:
            (folder / output_path).write_bytes(b"%PDF-test")

        return [convert]

    monkeypatch.setattr(word_preview, "build_convert_tools", build_preview_converter)
    (tmp_path / "workspace").mkdir()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        document = Document()
        paragraph = document.add_paragraph("Review this.")
        if revision_kind is not None:
            revision = OxmlElement(f"w:{revision_kind}")
            revision.set(qn("w:id"), "1")
            revision.set(qn("w:author"), "Reviewer")
            revision.append(paragraph.add_run("Revised text.")._r)
            paragraph._p.append(revision)
        document.save(tmp_path / "workspace" / "review.docx")
        params = {"path": "review.docx", "thread_id": "chat"}
        for _ in range(2):
            response = client.post("/api/attachment/docx", params=params)
            assert response.status_code == 200
            original = (tmp_path / "workspace" / "review.docx").read_bytes()
            assert (
                response.headers["X-Coscribe-File-Revision"] == hashlib.sha256(original).hexdigest()
            )
            assert response.headers["X-Coscribe-Has-Tracked-Changes"] == (
                "false" if revision_kind is None else "true"
            )


def _with_story(path: Path, part: str, xml: str) -> None:
    """A document that links to this header, footer or note part."""
    document = Document()
    kind = part.rstrip("0123456789")
    document.part.relate_to(
        Part(PackURI(f"/word/{part}.xml"), "application/xml", xml.encode(), document.part.package),
        f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}",
    )
    document.save(path)


@pytest.mark.parametrize("part", ["header1", "footer2", "footnotes", "endnotes"])
def test_preview_detects_revisions_outside_the_body(tmp_path: Path, part: str) -> None:
    path = tmp_path / "story.docx"
    _with_story(
        path,
        part,
        '<story xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:ins w:id="1"><w:r><w:t>Revised text</w:t></w:r></w:ins></story>',
    )
    assert word_preview._check_document(path)


@pytest.mark.parametrize("tag", REVISION_KINDS)
def test_preview_detects_formatting_and_table_revisions(tmp_path: Path, tag: str) -> None:
    path = tmp_path / "format.docx"
    document = Document()
    paragraph = document.add_paragraph("Reformatted.")
    change = OxmlElement(f"w:{tag}")
    change.set(qn("w:id"), "1")
    paragraph._p.append(change)
    document.save(path)
    assert word_preview._check_document(path)


def test_preview_detects_strict_namespace_revisions_in_a_header(tmp_path: Path) -> None:
    path = tmp_path / "strict-header.docx"
    _with_story(
        path,
        "header1",
        '<w:hdr xmlns:w="http://purl.oclc.org/ooxml/wordprocessingml/main">'
        '<w:ins w:id="1"><w:r><w:t>Revised text</w:t></w:r></w:ins></w:hdr>',
    )
    assert word_preview._check_document(path)


@pytest.mark.parametrize("xml", ["<w:hdr><unclosed>", "<!DOCTYPE hdr><hdr/>"])
def test_preview_treats_a_broken_header_as_damaged(tmp_path: Path, xml: str) -> None:
    path = tmp_path / "broken-header.docx"
    _with_story(path, "header1", xml)
    with pytest.raises(word_preview._WordPreviewError) as problem:
        word_preview._check_document(path)
    assert problem.value.problem is word_preview._PreviewProblem.DAMAGED


def test_preview_of_broken_zip_returns_existing_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        (tmp_path / "workspace" / "broken.docx").write_bytes(b"Not a ZIP archive")
        response = client.post(
            "/api/attachment/docx", params={"path": "broken.docx", "thread_id": "chat"}
        )
        assert response.status_code == 422
        assert "damaged or password-protected" in response.json()["error"]
