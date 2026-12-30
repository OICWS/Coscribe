"""A tracked replacement lands at its own deletion, not a different pending revision."""

from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from docx import Document

from coscribe.tools.office.document_tools import build_document_tools

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _view(path: Path) -> tuple[str, list[tuple[str, str, str]]]:
    with ZipFile(path) as package:
        root = ET.fromstring(package.read("word/document.xml"))
    text = "".join(t.text or "" for t in root.iter(_W + "t"))
    revisions = [
        (node.tag.removeprefix(_W), node.attrib[_W + "author"], "".join(node.itertext()))
        for node in root.iter()
        if node.tag in {_W + "ins", _W + "del"}
    ]
    return text, revisions


@pytest.mark.parametrize("old_first", [False, True])
@pytest.mark.parametrize("decision", ["AcceptTrackedChanges", "RejectTrackedChanges"])
def test_new_replacement_binds_to_its_own_deleted_text(
    tmp_path: Path, old_first: bool, decision: str
) -> None:
    path = tmp_path / "handover.docx"
    document = Document()
    line = "obsolete: Ship Tuesday at noon." if old_first else "Ship Tuesday at noon. obsolete:"
    document.add_paragraph(line)
    document.save(path)
    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}  # type: ignore[attr-defined]
    tools["DeleteDocumentText"](path=path.name, text="obsolete:", author="Reviewer")
    original, prior = _view(path)
    assert original == line.replace("obsolete:", "")
    assert prior == [("del", "Reviewer", "obsolete:")]

    tools["ReplaceDocumentText"](path=path.name, find="Tuesday", replace="Friday", author="Editor")
    text, revisions = _view(path)
    assert text == original.replace("Tuesday", "Friday")
    replacement = [("del", "Editor", "Tuesday"), ("ins", "Editor", "Friday")]
    assert revisions == (prior + replacement if old_first else replacement + prior)

    tools[decision](path=path.name, author="Editor")
    text, revisions = _view(path)
    assert text == (
        original.replace("Tuesday", "Friday") if decision == "AcceptTrackedChanges" else original
    )
    assert revisions == prior


def test_repeated_edits_preserve_a_second_replacement_and_an_unrelated_paragraph(
    tmp_path: Path,
) -> None:
    path = tmp_path / "handover.docx"
    document = Document()
    document.add_paragraph("Ship Tuesday at noon. Collect Thursday at dusk.")
    document.add_paragraph("Leave this paragraph alone.")
    document.save(path)
    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}  # type: ignore[attr-defined]

    # The first edit is in a clean document. Its deletion and insertion then both
    # occur later in the paragraph than the second edit's target.
    tools["ReplaceDocumentText"](path=path.name, find="Thursday", replace="Sunday", author="First")
    untouched = "Leave this paragraph alone."
    assert _view(path)[0] == "Ship Tuesday at noon. Collect Sunday at dusk." + untouched
    tools["ReplaceDocumentText"](path=path.name, find="Tuesday", replace="Friday", author="Second")
    text, revisions = _view(path)
    assert text == "Ship Friday at noon. Collect Sunday at dusk." + untouched
    assert revisions == [
        ("del", "Second", "Tuesday"),
        ("ins", "Second", "Friday"),
        ("del", "First", "Thursday"),
        ("ins", "First", "Sunday"),
    ]
    tools["AcceptTrackedChanges"](path=path.name, author="Second")
    tools["RejectTrackedChanges"](path=path.name, author="First")
    assert [p.text for p in Document(path).paragraphs] == [
        "Ship Friday at noon. Collect Thursday at dusk.",
        untouched,
    ]
