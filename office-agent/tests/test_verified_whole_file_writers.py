"""Whole-file output is authorized against the file present when rendering began."""

from collections.abc import Callable
from functools import partial
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from docx.document import Document as WordDocument
from pptx import Presentation
from pptx.presentation import Presentation as SlideDeck

from coscribe.tools.office.docx import DocxToolkit, build_docx_tools
from coscribe.tools.presentations import build_presentation_tools

from .tools.office.pptx.test_templates import _make_fake_template

Writer = tuple[Path, Callable[..., dict[str, Any]]]


@pytest.fixture(params=["WriteDocument", "WritePresentation", "FillTemplate"])
def writer(
    tmp_path: Path, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Writer:
    monkeypatch.chdir(tmp_path)
    if request.param == "WriteDocument":
        tools = build_docx_tools(DocxToolkit(tmp_path))
        path = tmp_path / "report.docx"
    else:
        if request.param == "FillTemplate":
            _make_fake_template(tmp_path, monkeypatch, [1])
        tools = build_presentation_tools(tmp_path)
        path = tmp_path / "report.pptx"
    write = next(tool for tool in tools if tool.__name__ == request.param)
    extra = {"template_id": "fake"} if request.param == "FillTemplate" else {}
    return path, partial(write, path=path.name, content="# Replacement\n- Current", **extra)


def _package(path: Path, title: str) -> bytes:
    stream = BytesIO()
    if path.suffix == ".docx":
        doc = Document()
        doc.add_paragraph(title)
        doc.sections[0].header.paragraphs[0].text = "Prior header"
        doc.save(stream)
    else:
        deck = Presentation()
        for text in (title, "Second"):
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = text
        deck.save(stream)
    return stream.getvalue()


def _assert_replaced(path: Path) -> None:
    if path.suffix == ".docx":
        doc = Document(path)
        assert doc.paragraphs[0].text == "Replacement"
        assert doc.sections[0].header.paragraphs[0].text == ""
    else:
        (slide,) = Presentation(path).slides
        assert slide.shapes.title.text == "Replacement"


def test_new_path_keeps_the_creation_result(writer: Writer) -> None:
    path, write = writer
    result = write()
    assert "receipt" not in result
    assert result["path"] == path.name
    assert result["bytes_written"] == path.stat().st_size
    _assert_replaced(path)


def test_receipt_describes_the_previous_file(writer: Writer) -> None:
    path, write = writer
    path.write_bytes(_package(path, "Prior"))
    if path.suffix == ".docx":
        with ZipFile(path) as package:
            previous = {"previous_parts": len(package.namelist())}
    else:
        previous = {"previous_slides": 2}
    assert write()["receipt"] == {
        "requested": ["whole file replacement"],
        **previous,
        "allowed_consequences": [],
        "collateral": [],
    }
    _assert_replaced(path)


@pytest.mark.parametrize("changed", ["output", "template"])
def test_another_save_during_rendering_wins(
    writer: Writer, monkeypatch: pytest.MonkeyPatch, changed: str
) -> None:
    path, write = writer
    before = _package(path, "Prior")
    path.write_bytes(before)
    edited = path
    if changed == "template":
        edited = path.with_name("fake_template.pptx")
        if not edited.exists():
            edited = path.with_stem("template")
            edited.write_bytes(_package(path, "Template"))
            write = partial(write, template_path=edited.name)
    other = _package(path, "Saved by another writer")
    cls = WordDocument if path.suffix == ".docx" else SlideDeck
    save = cls.save

    def race(document: Any, output: Any) -> None:
        edited.write_bytes(other)
        save(document, output)

    monkeypatch.setattr(cls, "save", race)
    with pytest.raises(ValueError, match="changed"):
        write()
    assert edited.read_bytes() == other
    if edited != path:
        assert path.read_bytes() == before


def test_unplanned_package_is_refused(writer: Writer, monkeypatch: pytest.MonkeyPatch) -> None:
    path, write = writer
    before = _package(path, "Prior")
    path.write_bytes(before)
    write_bytes = Path.write_bytes
    stages = []

    def damage(target: Path, data: bytes) -> int:
        if target.parent == path.parent and target.match(".coscribe-*.tmp"):
            stages.append(target)
            extra = BytesIO()
            if path.suffix == ".docx":
                doc = Document(BytesIO(data))
                assert doc.paragraphs[0].text == "Replacement"
                doc.add_paragraph("Unrequested text")
                doc.save(extra)
            else:
                deck = Presentation(BytesIO(data))
                assert deck.slides[0].shapes.title.text == "Replacement"
                deck.slides.add_slide(deck.slide_layouts[1])
                deck.save(extra)
            data = extra.getvalue()
        return write_bytes(target, data)

    monkeypatch.setattr(Path, "write_bytes", damage)
    with pytest.raises(ValueError, match="verify|collateral|changed"):
        write()
    assert stages and all(not stage.exists() for stage in stages)
    assert path.read_bytes() == before


def test_word_keeps_the_template_header_and_new_comment_when_replacing_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "draft.docx"
    path.write_bytes(_package(path, "Prior"))
    result = DocxToolkit(tmp_path).write_docx(
        path.name, "# Replacement\n\nCheck this. {{comment: for review}}", template_path=path.name
    )
    doc = Document(path)
    assert result["receipt"]["requested"] == ["whole file replacement"]
    assert doc.sections[0].header.paragraphs[0].text == "Prior header"
    assert doc.paragraphs[0].text == "Replacement"
    with ZipFile(path) as package:
        assert b"for review" in package.read("word/comments.xml")
