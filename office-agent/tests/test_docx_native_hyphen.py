"""Keep Word identifiers with and without a native nonbreaking hyphen distinct."""

from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement

from coscribe.tools import build_file_tools
from coscribe.tools.office.docx import DocxToolkit, build_docx_tools

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HARD = "\u2011"


def _fixture(root: Path, *plain: str) -> tuple[Path, dict[str, Any]]:
    path = root / "orders.docx"
    document = Document()
    p = document.add_paragraph()
    p.add_run("Invoice: ")
    run = p.add_run("INV")
    run.bold = True
    run._r.append(OxmlElement("w:noBreakHyphen"))
    run.add_text("123")
    for value in plain:
        document.add_paragraph(value)
    document.add_paragraph("Leave this line alone.")
    document.save(path)
    tools = {
        t.__name__: t
        for t in build_file_tools(root, office_tools=build_docx_tools(DocxToolkit(root)))
    }
    assert f"INV{_HARD}123" in tools["Read"](path=path.name)
    return path, tools


def _content(path: Path) -> tuple[list[str], int]:
    with ZipFile(path) as z:
        doc = ET.fromstring(z.read("word/document.xml"))
    lines = [
        "".join(
            node.text or "" if node.tag == _W + "t" else _HARD
            for node in p.iter()
            if node.tag in {_W + "t", _W + "noBreakHyphen"}
        )
        for p in doc.iter(_W + "p")
    ]
    return lines, len(list(doc.iter(_W + "noBreakHyphen")))


def test_an_absent_undashed_code_is_refused_without_writing(tmp_path: Path) -> None:
    path, tools = _fixture(tmp_path)
    source = path.read_bytes()
    with pytest.raises(ValueError, match="not found"):
        tools["Edit"](path=path.name, old_text="INV123", new_text="PAID")
    assert path.read_bytes() == source


@pytest.mark.parametrize("all_matches", [False, True])
def test_only_a_real_undashed_code_matches(tmp_path: Path, all_matches: bool) -> None:
    path, tools = _fixture(tmp_path, "INV123", "INV-123")
    result = tools["Edit"](
        path=path.name, old_text="INV123", new_text="PAID", replace_all=all_matches
    )
    lines, native_count = _content(path)
    assert result["replacements"] == 1
    assert lines == [f"Invoice: INV{_HARD}123", "PAID", "INV-123", "Leave this line alone."]
    assert native_count == 1


@pytest.mark.parametrize("hyphen", [_HARD, "-"])
def test_a_whole_code_update_keeps_the_native_hyphen_and_format(
    tmp_path: Path, hyphen: str
) -> None:
    path, tools = _fixture(tmp_path)
    tools["MultiEdit"](
        path=path.name,
        edits=[{"old_text": f"INV{hyphen}123", "new_text": f"INV{hyphen}124"}],
    )
    lines, native_count = _content(path)
    assert lines == [f"Invoice: INV{_HARD}124", "Leave this line alone."]
    assert native_count == 1
    assert Document(path).paragraphs[0].runs[-1].bold


def test_removing_the_whole_dashed_code_leaves_no_stray_hyphen(tmp_path: Path) -> None:
    path, tools = _fixture(tmp_path)
    tools["Edit"](path=path.name, old_text="INV-123", new_text="PAID")
    assert _content(path) == (["Invoice: PAID", "Leave this line alone."], 0)


def test_a_dashed_lookup_cannot_silently_choose_between_equivalent_codes(tmp_path: Path) -> None:
    path, tools = _fixture(tmp_path, "INV-123", "INV123")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="appears 2 times"):
        tools["Edit"](path=path.name, old_text="INV-123", new_text="PAID")
    assert path.read_bytes() == before


def test_editing_only_digits_leaves_the_native_element_in_place(tmp_path: Path) -> None:
    path, tools = _fixture(tmp_path)
    tools["Edit"](path=path.name, old_text="123", new_text="124")
    assert _content(path) == ([f"Invoice: INV{_HARD}124", "Leave this line alone."], 1)


@pytest.mark.parametrize(("find", "replacement"), [(f"INV{_HARD}123", "INV-123"), (_HARD, "-")])
def test_explicit_hyphen_change_is_not_silently_reported_as_done(
    tmp_path: Path, find: str, replacement: str
) -> None:
    path, tools = _fixture(tmp_path)
    tools["Edit"](path=path.name, old_text=find, new_text=replacement)
    assert _content(path) == (["Invoice: INV-123", "Leave this line alone."], 0)


def test_explicit_replace_all_keeps_each_dashed_spelling_and_skips_undashed(tmp_path: Path) -> None:
    path, tools = _fixture(tmp_path, "INV-123", "INV123")
    result = tools["Edit"](path=path.name, old_text="INV-123", new_text="INV-124", replace_all=True)
    assert result["replacements"] == 2
    assert _content(path) == (
        [f"Invoice: INV{_HARD}124", "INV-124", "INV123", "Leave this line alone."],
        1,
    )


@pytest.mark.parametrize(
    ("replacement", "expected"),
    [("123-", f"123{_HARD}"), ("-124", f"{_HARD}124")],
)
def test_a_leading_native_hyphen_can_move_or_stay_put(
    tmp_path: Path, replacement: str, expected: str
) -> None:
    path, tools = _fixture(tmp_path)
    document = Document()
    paragraph = document.add_paragraph()
    run = paragraph.add_run()
    run.bold = True
    run._r.append(OxmlElement("w:noBreakHyphen"))
    run.add_text("123")
    document.add_paragraph("Leave this line alone.")
    document.save(path)
    tools["Read"](path=path.name)

    result = tools["Edit"](path=path.name, old_text="-123", new_text=replacement)
    assert result["replacements"] == 1
    assert _content(path) == ([expected, "Leave this line alone."], 1)
    assert Document(path).paragraphs[0].runs[0].bold
