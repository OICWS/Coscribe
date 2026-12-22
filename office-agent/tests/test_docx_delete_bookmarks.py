"""A section deletion must not strand half a Word bookmark in retained content."""

from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from coscribe.tools.office.document_tools import build_document_tools


def _fixture(path: Path, start: str, end: str) -> None:
    document = Document()
    paragraphs: dict[str, Any] = {}
    for heading in ("Before", "Remove", "Appendix"):
        document.add_heading(heading, level=1)
        paragraphs[heading] = document.add_paragraph(heading + " text")._p

    # A cached REF in the appendix still looks readable after its bookmark is broken.
    opening = OxmlElement("w:bookmarkStart")
    opening.set(qn("w:id"), "7")
    opening.set(qn("w:name"), "ServiceWindow")
    paragraphs[start].insert(0, opening)
    closing = OxmlElement("w:bookmarkEnd")
    closing.set(qn("w:id"), "7")
    paragraphs[end].append(closing)
    if start != "Remove" or end != "Remove":
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), " REF ServiceWindow ")
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = "Cached service hours"
        run.append(text)
        field.append(run)
        paragraphs["Appendix"].append(field)
    document.save(path)


def _delete(root: Path, **options: Any) -> Any:
    tools = {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]
    return tools["EditDocumentStructure"](
        path="source.docx", operations=[{"op": "delete_section", "section": "Remove"}], **options
    )


@pytest.mark.parametrize(("start", "end"), [("Before", "Remove"), ("Remove", "Appendix")])
@pytest.mark.parametrize("track", [False, True])
@pytest.mark.parametrize("as_copy", [False, True])
def test_refuse_split_bookmark_without_publishing(
    tmp_path: Path, start: str, end: str, track: bool, as_copy: bool
) -> None:
    source = tmp_path / "source.docx"
    _fixture(source, start, end)
    original = source.read_bytes()
    with pytest.raises(ValueError, match="bookmark"):
        _delete(
            tmp_path, track_changes=track, **({"output_path": "edited.docx"} if as_copy else {})
        )
    assert source.read_bytes() == original
    assert not (tmp_path / "edited.docx").exists()


@pytest.mark.parametrize("location", ["Remove", "Appendix"])
def test_a_whole_bookmark_does_not_block_section_deletion(tmp_path: Path, location: str) -> None:
    source = tmp_path / "source.docx"
    _fixture(source, location, location)
    original = source.read_bytes()
    _delete(tmp_path, output_path="edited.docx")
    assert source.read_bytes() == original
    edited = Document(tmp_path / "edited.docx")
    assert [p.text for p in edited.paragraphs if p.style.name == "Heading 1"] == [
        "Before",
        "Appendix",
    ]
    expected = ["7"] if location == "Appendix" else []
    body = edited.element.body
    for tag in ("w:bookmarkStart", "w:bookmarkEnd"):
        assert [node.get(qn("w:id")) for node in body.iter(qn(tag))] == expected
    assert [field.get(qn("w:instr")) for field in body.iter(qn("w:fldSimple"))] == (
        [" REF ServiceWindow "] if expected else []
    )
