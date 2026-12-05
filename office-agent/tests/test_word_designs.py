"""A gallery design the person names comes from the Word installed here: the tool lists a
gallery's designs as that Word names them, and inserts one into a copy of the document that
replaces the original only once Word saved it. Word itself is faked; the real run is WordEval's
gallery cases graded in Word on Windows."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from docx import Document

from coscribe.tools import _office_com
from coscribe.tools.office.docx import DocxToolkit


class _FakeWord:
    """Stands in for PowerShell driving Word: records each job and does what Word would."""

    def __init__(self) -> None:
        self.runs: list[dict[str, Any]] = []
        self.designs = [{"name": "Ion (Light)", "description": "Title and author"}]
        self.fail = ""

    def __call__(
        self, command: list[str], timeout: float, marker: str, env: dict[str, str] | None = None
    ) -> None:
        assert env is not None
        self.runs.append({"script": command[-1], "env": env})
        if self.fail:
            raise subprocess.CalledProcessError(1, command, b"", self.fail.encode())
        if "COSCRIBE_NAME" not in env:
            Path(env["COSCRIBE_TARGET"]).write_text(json.dumps(self.designs), encoding="utf-8")
            return None
        copy = Path(env["COSCRIBE_SOURCE"])
        fields = json.loads(env["COSCRIBE_FIELDS"])
        document = Document(str(copy))
        document.sections[0].footer.paragraphs[0].text = fields["title"].upper()
        document.save(str(copy))
        Path(env["COSCRIBE_TARGET"]).write_text(json.dumps(["title"]), encoding="utf-8")
        return None


@pytest.fixture
def word(monkeypatch: pytest.MonkeyPatch) -> _FakeWord:
    fake = _FakeWord()
    monkeypatch.setattr(_office_com, "run_until_marker", fake)
    monkeypatch.setattr(_office_com, "installed", lambda prog_id: prog_id == "Word.Application")
    return fake


@pytest.fixture
def report(tmp_path: Path) -> Path:
    path = tmp_path / "report.docx"
    document = Document()
    document.add_paragraph("Alpha TARGET Omega.")
    document.save(str(path))
    return path


def test_an_empty_name_lists_the_gallery_as_this_word_names_it(
    word: _FakeWord, report: Path, tmp_path: Path
) -> None:
    result = DocxToolkit(tmp_path).insert_word_design("report.docx", "footer")

    assert result == {"gallery": "footer", "designs": word.designs}
    (run,) = word.runs
    assert run["env"]["COSCRIBE_GALLERY"] == "4"
    assert "LoadBuildingBlocks" in run["script"]


def test_the_named_design_goes_into_a_copy_with_its_fields_then_replaces_the_file(
    word: _FakeWord, report: Path, tmp_path: Path
) -> None:
    result = DocxToolkit(tmp_path).insert_word_design(
        "report.docx",
        "footer",
        "Ion (Light)'; Remove-Item x; '",
        {"title": "Quarterly Review", "School": "Contoso University"},
    )

    (run,) = word.runs
    assert Path(run["env"]["COSCRIBE_SOURCE"]) != report
    assert run["env"]["COSCRIBE_PLACE"] == "footer-replace"
    assert "Remove-Item" not in run["script"] and "Remove-Item" in run["env"]["COSCRIBE_NAME"]
    assert "XMLMapping" in run["script"]
    assert "BuildingBlockType -eq 2" in run["script"]
    assert "Headers.Item(1).Shapes" in run["script"] and "Name.Trim()" in run["script"]
    assert result["inserted"] is True and result["footer"] == "QUARTERLY REVIEW"
    assert result["fields_not_in_design"] == ["School"]
    assert Document(str(report)).paragraphs[0].text == "Alpha TARGET Omega."


def test_a_failed_insert_leaves_the_document_as_it_was(
    word: _FakeWord, report: Path, tmp_path: Path
) -> None:
    word.fail = "Word has no design of that name in this gallery."
    before = report.read_bytes()

    with pytest.raises(ValueError, match="no design of that name"):
        DocxToolkit(tmp_path).insert_word_design("report.docx", "header", "Nope")

    assert report.read_bytes() == before


def test_without_word_nothing_is_inserted_and_the_reply_says_so(
    monkeypatch: pytest.MonkeyPatch, report: Path, tmp_path: Path
) -> None:
    monkeypatch.setattr(_office_com, "installed", lambda prog_id: False)
    before = report.read_bytes()

    result = DocxToolkit(tmp_path).insert_word_design("report.docx", "header", "ViewMaster")

    assert result["inserted"] is False and "not installed" in str(result["reason"])
    assert report.read_bytes() == before


def test_an_unknown_gallery_is_refused(word: _FakeWord, report: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="gallery is one of"):
        DocxToolkit(tmp_path).insert_word_design("report.docx", "sidebar", "Ion")
    assert word.runs == []


@pytest.mark.parametrize(
    ("gallery", "place"),
    [
        ("watermark", "header-keep"),
        ("cover_page", "start"),
        ("text_box", "paragraph"),
        ("page_number_here", "paragraph"),
    ],
)
def test_each_gallery_goes_where_words_own_gallery_puts_it(
    word: _FakeWord, report: Path, tmp_path: Path, gallery: str, place: str
) -> None:
    word.fail = "stop after recording"
    with pytest.raises(ValueError):
        DocxToolkit(tmp_path).insert_word_design("report.docx", gallery, "Any", near_text="TARGET")
    (run,) = word.runs
    assert run["env"]["COSCRIBE_PLACE"] == place and run["env"]["COSCRIBE_NEAR"] == "TARGET"
