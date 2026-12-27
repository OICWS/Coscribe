"""EditDocumentStructure: structural edits to an existing Word file, everything else untouched."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import PIL.Image
import pytest
from coscribe_ooxml import assert_wml_valid
from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt
from lxml import etree

from coscribe.tools.files import build_file_tools
from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.docx import toolkit
from coscribe.tools.office.docx._structure import summary

_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = f"{{{_WORD}}}"

_HANDBOOK = (
    "Staff handbook\n\nThis handbook sets out how we work.\n\n"
    "# Onboarding\n\n- A laptop on day one.\n\n"
    "# Working hours\n\n- Core hours are 10 to 16.\n\n## Overtime\n\nAgreed in advance.\n\n"
    "# Safety\n\n- Report accidents within one hour.\n\n"
    "# Contacts\n\n| Who | Ext |\n| --- | --- |\n| HR | 305 |"
)


def _tools(root: Path) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]
    tools["WriteDocument"](path="h.docx", content=_HANDBOOK)
    return tools


def _outline(path: Path) -> list[tuple[str, str]]:
    return [(p.style.name, p.text) for p in Document(str(path)).paragraphs]


def test_insert_after_a_section_uses_the_documents_styles(tmp_path: Path) -> None:
    tools = _tools(tmp_path)

    result = tools["EditDocumentStructure"](
        path="h.docx",
        operations=[
            {
                "op": "insert",
                "after_section": "Working hours",
                "content": "# Remote work\n\n- Two days a week.",
            }
        ],
    )

    outline = _outline(tmp_path / "h.docx")
    assert result["done"] == ["operation 1 (insert): inserted 2 block(s)"]
    assert result["document"]["headings"][2:4] == ["## Overtime", "# Remote work"]
    assert result["document"]["tables"] == 1 and not result["document"]["contents_list"]
    position = outline.index(("Heading 1", "Remote work"))
    assert outline[position - 1] == ("Normal", "Agreed in advance.")
    assert outline[position + 1] == ("List Bullet", "Two days a week.")
    assert outline[position + 2] == ("Heading 1", "Safety")


def test_a_section_moves_with_its_subsections_and_the_rest_stays(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    before = _outline(tmp_path / "h.docx")

    tools["EditDocumentStructure"](
        path="h.docx",
        operations=[{"op": "move_section", "section": "Working hours", "after_section": "Safety"}],
    )

    after = _outline(tmp_path / "h.docx")
    assert sorted(after) == sorted(before)
    headings = [text for style, text in after if style.startswith("Heading")]
    assert headings == ["Onboarding", "Safety", "Working hours", "Overtime", "Contacts"]
    assert Document(str(tmp_path / "h.docx")).tables[0].rows[1].cells[0].text == "HR"


def test_delete_section_removes_the_heading_and_everything_under_it(tmp_path: Path) -> None:
    tools = _tools(tmp_path)

    tools["EditDocumentStructure"](
        path="h.docx", operations=[{"op": "delete_section", "section": "Working hours"}]
    )

    texts = [text for _, text in _outline(tmp_path / "h.docx")]
    assert "Working hours" not in texts and "Overtime" not in texts
    assert "Agreed in advance." not in texts and "Safety" in texts


def test_a_contents_list_names_every_heading_once_under_its_title(tmp_path: Path) -> None:
    tools = _tools(tmp_path)

    tools["EditDocumentStructure"](
        path="h.docx",
        operations=[
            {"op": "insert", "after": "This handbook", "content": "# Contents\n\n[TOC]"},
            {"op": "move_section", "section": "Safety", "before": "Onboarding"},
        ],
    )

    outline = _outline(tmp_path / "h.docx")
    title = outline.index(("TOC Heading", "Contents"))
    entries = [text for _, text in outline[title + 1 : title + 6]]
    assert entries == ["Safety", "Onboarding", "Working hours", "Overtime", "Contacts"]


def test_tracked_insert_and_delete_use_ids_above_the_documents_own(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    tools["ReplaceDocumentText"](path="h.docx", find="day one", replace="the first day")

    tools["EditDocumentStructure"](
        path="h.docx",
        track_changes=True,
        operations=[
            {"op": "insert", "after_section": "Safety", "content": "# Remote work"},
            {"op": "delete_section", "section": "Onboarding"},
        ],
    )

    body = Document(str(tmp_path / "h.docx")).element.body
    ids = [e.get(f"{_W}id") for e in body.iter(f"{_W}ins", f"{_W}del")]
    assert len(ids) == len(set(ids)) > 2
    assert "Onboarding" in "".join(t.text or "" for t in body.iter(f"{_W}delText"))


def _paragraph_tools(path: Path, *, blank: bool = False) -> dict[str, Any]:
    document = Document()
    lines = ["North", "", "South"] if blank else ["North", "South"]
    for number, text in enumerate(lines, 1):
        p = document.add_paragraph(text)
        p._p.set(qn("w14:paraId"), f"{number:08X}")
        p.paragraph_format.space_after = Pt(10 + number)
    document.save(path)
    tools = build_file_tools(path.parent, office_tools=build_document_tools(path.parent))
    return {tool.__name__: tool for tool in tools}


def _body_xml(path: Path) -> bytes:
    document = Document(path)
    assert_wml_valid(document.element, "tracked insert")
    return etree.tostring(document.element.body, method="c14n", exclusive=True)


def _insert_tracked(tools: dict[str, Any], path: Path, author: str, content: str) -> None:
    tools["Read"](path=path.name)
    result = tools["EditDocumentStructure"](
        path=path.name,
        track_changes=True,
        author=author,
        operations=[{"op": "insert", "after": "North", "content": content}],
    )
    assert result["receipt"]["collateral"] == []


@pytest.mark.parametrize(
    ("content", "shown", "style"),
    [
        ("Middle", "Middle", "Normal"),
        ("## Heading", "Heading", "Heading 2"),
        ("- Item", "Item", "List Bullet"),
        ("1. Step", "Step", "List Number"),
        ("See [guide](https://example.invalid/y) now.", "See guide now.", "Normal"),
    ],
)
@pytest.mark.parametrize("decision", ["reject", "accept", "other author"])
def test_a_tracked_insert_includes_the_paragraph_end(
    tmp_path: Path, content: str, shown: str, style: str, decision: str
) -> None:
    path = tmp_path / "insert.docx"
    tools = _paragraph_tools(path)
    original = _body_xml(path)
    _insert_tracked(tools, path, "Aster", content)
    tracked = _body_xml(path)
    changes = tools["ReadDocumentReview"](path=path.name)["changes"]
    assert all(c["kind"] == "insert" and c["author"] == "Aster" and c["date"] for c in changes)
    assert len({c["id"] for c in changes}) == len(changes)

    action = "AcceptTrackedChanges" if decision == "accept" else "RejectTrackedChanges"
    result = tools[action](
        path=path.name, author="Birch" if decision == "other author" else "Aster"
    )
    assert result["receipt"]["collateral"] == [] and "not_settled" not in result
    remaining = tools["ReadDocumentReview"](path=path.name)["changes"]
    saved = _body_xml(path)
    if decision == "other author":
        assert result["rejected"] == 0 and remaining == changes and saved == tracked
    elif decision == "accept":
        assert result["accepted"] == len(changes) and not remaining
        assert _outline(path) == [("Normal", "North"), (style, shown), ("Normal", "South")]
        if "[" in content:
            (link,) = Document(path).paragraphs[1].hyperlinks
            assert link.address == "https://example.invalid/y"
    else:
        assert result["rejected"] == len(changes) and not remaining
        assert [p.text for p in Document(path).paragraphs] == ["North", "South"]
        assert saved == original
        assert [c.get("of", "text") for c in changes].count("paragraph end") == 1
        assert "".join(c["text"] for c in changes if "of" not in c) == shown


@pytest.mark.parametrize(
    "content", ["Middle", "## Heading\n\nSee [guide](https://example.invalid/y) now."]
)
def test_insertions_can_be_rejected_in_the_order_listed(tmp_path: Path, content: str) -> None:
    path = tmp_path / "order.docx"
    tools = _paragraph_tools(path)
    original = _body_xml(path)
    _insert_tracked(tools, path, "Aster", content)
    saved = path.read_bytes()
    changes = tools["ReadDocumentReview"](path=path.name)["changes"]
    expected = []
    for p in Document(path).paragraphs[1:-1]:
        expected.extend(p._p.xpath(".//w:ins[w:r]/@w:id"))
        expected.extend(p._p.xpath("./w:pPr/w:rPr/w:ins/@w:id"))
    assert [c["id"] for c in changes] == expected

    # An explicit request to join different formats must still fail in the order given.
    operations = [{"op": "reject", "change": c["id"]} for c in changes]
    with pytest.raises(ValueError, match="operation 1: .*another format"):
        tools["EditDocumentReview"](path=path.name, operations=list(reversed(operations)))
    assert path.read_bytes() == saved

    tools["EditDocumentReview"](path=path.name, operations=operations)
    assert _body_xml(path) == original


def test_rejecting_an_insert_preserves_another_author_and_an_empty_paragraph(
    tmp_path: Path,
) -> None:
    path = tmp_path / "mixed.docx"
    tools = _paragraph_tools(path, blank=True)
    _insert_tracked(tools, path, "Birch", "Keep pending")
    before = _body_xml(path)
    pending = tools["ReadDocumentReview"](path=path.name)["changes"]
    _insert_tracked(tools, path, "Aster", "Remove this")
    tools["RejectTrackedChanges"](path=path.name, author="Aster")
    assert tools["ReadDocumentReview"](path=path.name)["changes"] == pending
    assert _body_xml(path) == before


@pytest.mark.parametrize(
    ("operation", "message"),
    [
        ({"op": "insert", "content": "x", "after": "Nowhere"}, "no paragraph reads"),
        ({"op": "insert", "content": "x"}, "exactly one of"),
        ({"op": "move_section", "section": "Safety", "after": "Report accidents"}, "inside"),
        ({"op": "move_section", "section": "Report accidents", "after": "Onboarding"}, "heading"),
        ({"op": "rename"}, "op must be one of"),
    ],
)
def test_a_bad_operation_saves_nothing(
    tmp_path: Path, operation: dict[str, str], message: str
) -> None:
    tools = _tools(tmp_path)
    original = (tmp_path / "h.docx").read_bytes()

    with pytest.raises(ValueError, match=message):
        tools["EditDocumentStructure"](
            path="h.docx",
            operations=[{"op": "delete_section", "section": "Contacts"}, operation],
        )

    assert (tmp_path / "h.docx").read_bytes() == original


def test_tracking_refuses_a_move_and_a_tables_deletion(tmp_path: Path) -> None:
    tools = _tools(tmp_path)

    with pytest.raises(ValueError, match="can't be tracked"):
        tools["EditDocumentStructure"](
            path="h.docx",
            track_changes=True,
            operations=[{"op": "move_section", "section": "Safety", "before": "Onboarding"}],
        )
    with pytest.raises(ValueError, match="holds a table"):
        tools["EditDocumentStructure"](
            path="h.docx",
            track_changes=True,
            operations=[{"op": "delete_section", "section": "Contacts"}],
        )


def test_output_path_leaves_the_original_and_new_tables_match_its_style(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    document = Document(str(tmp_path / "h.docx"))
    document.tables[0].style = document.styles["Light Grid Accent 1"]
    document.save(str(tmp_path / "h.docx"))
    original = (tmp_path / "h.docx").read_bytes()

    tools["EditDocumentStructure"](
        path="h.docx",
        output_path="h2.docx",
        operations=[
            {"op": "insert", "after_section": "Safety", "content": "| A | B |\n| --- | --- |"}
        ],
    )

    assert (tmp_path / "h.docx").read_bytes() == original
    tables = Document(str(tmp_path / "h2.docx")).tables
    assert [t.style.name for t in tables] == ["Light Grid Accent 1"] * 2
    (new,) = [t for t in tables if t.rows[0].cells[0].text == "A"]
    assert not any(run.bold for cell in new.rows[0].cells for run in cell.paragraphs[0].runs)
    with pytest.raises(FileExistsError):
        tools["EditDocumentStructure"](
            path="h.docx",
            output_path="h2.docx",
            operations=[{"op": "delete_section", "section": "Safety"}],
        )


def test_the_structure_view_shows_what_the_markdown_leaves_out(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    document = Document(str(tmp_path / "h.docx"))
    document.sections[0].header.paragraphs[0].text = "Acme Ltd"
    document.add_paragraph().add_run().add_picture(str(_png(tmp_path)))
    document.save(str(tmp_path / "h.docx"))
    tools["EditDocumentStructure"](
        path="h.docx",
        operations=[{"op": "insert", "after": "This handbook", "content": "# Contents\n\n[TOC]"}],
    )

    view, _note = tools["ReadDocument"](path="h.docx", view="structure").rsplit("\n\n", 1)
    lines = view.splitlines()

    assert lines[:4] == [
        "[Normal] Staff handbook",
        "[Normal] This handbook sets out how we work.",
        "[TOC Heading] Contents",
        "contents list (5 entries)",
    ]
    assert "[List Bullet] A laptop on day one." in lines
    assert any(line.startswith("table 2x2 [") and line.endswith("]: Who | Ext") for line in lines)
    assert any("+ picture" in line for line in lines)
    assert lines[-1].startswith("section 1: page ") and "header: Acme Ltd" in lines[-1]
    with pytest.raises(ValueError, match="structure"):
        tools["ReadDocument"](path="h.docx", view="xml")


def _png(tmp_path: Path) -> Path:
    from PIL import Image

    path = tmp_path / "p.png"
    Image.new("RGB", (40, 20), "white").save(path)
    return path


def _bookmark(document: Any, first: str, last: str, kind: str = "bookmark") -> None:
    """From the start of one paragraph to the end of another."""
    paragraphs = {p.text: p._p for p in document.paragraphs}
    start, end = (
        ("bookmarkStart", "bookmarkEnd")
        if kind == "bookmark"
        else ("commentRangeStart", "commentRangeEnd")
    )
    for name, text, at in ((start, first, 0), (end, last, None)):
        mark = OxmlElement(f"w:{name}")
        mark.set(qn("w:id"), "70")
        if name == "bookmarkStart":
            mark.set(qn("w:name"), "span")
        paragraph = paragraphs[text]
        if at is None:
            paragraph.append(mark)
        else:
            paragraph.insert(1 if paragraph.pPr is not None else 0, mark)


@pytest.mark.parametrize("kind", ["bookmark", "comment", "field"])
@pytest.mark.parametrize("place", ["before", "after_section"])
@pytest.mark.parametrize("moved", ["Onboarding", "Working hours"])
def test_a_section_that_holds_one_end_of_a_range_does_not_move(
    tmp_path: Path, kind: str, place: str, moved: str
) -> None:
    tools = _tools(tmp_path)
    path = tmp_path / "h.docx"
    document = Document(str(path))
    if kind == "field":
        paragraphs = {p.text: p for p in document.paragraphs}
        for text, value in (("Onboarding", "begin"), ("Working hours", "end")):
            mark = OxmlElement("w:fldChar")
            mark.set(qn("w:fldCharType"), value)
            paragraphs[text].add_run()._r.append(mark)
    else:
        _bookmark(document, "Onboarding", "Core hours are 10 to 16.", kind)
    document.save(str(path))
    before = path.read_bytes()
    with pytest.raises(ValueError, match="only partly in this section"):
        tools["EditDocumentStructure"](
            path="h.docx",
            operations=[{"op": "move_section", "section": moved, place: "Contacts"}],
        )
    assert path.read_bytes() == before


def test_a_whole_bookmark_moves_and_one_across_other_sections_stays(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    path = tmp_path / "h.docx"
    document = Document(str(path))
    _bookmark(document, "Safety", "Report accidents within one hour.")
    document.save(str(path))
    move = {"op": "move_section", "section": "Safety", "after_section": "Contacts"}
    result = tools["EditDocumentStructure"](path="h.docx", operations=[move])
    assert result["receipt"]["collateral"] == []
    marks = Document(str(path)).element.xpath(".//w:bookmarkStart | .//w:bookmarkEnd")
    assert [m.tag for m in marks] == [qn("w:bookmarkStart"), qn("w:bookmarkEnd")]


@pytest.mark.parametrize("track", [True, False])
@pytest.mark.parametrize(
    "content", ["Signed today.", "## Signature", "| A | B |\n|---|---|\n| 1 | 2 |"]
)
def test_content_goes_after_the_last_section(tmp_path: Path, content: str, track: bool) -> None:
    tools = _tools(tmp_path)
    before = [text for _, text in _outline(tmp_path / "h.docx")]
    blocks = len(Document(str(tmp_path / "h.docx")).element.body)
    tools["EditDocumentStructure"](
        path="h.docx",
        track_changes=track,
        operations=[{"op": "insert", "after_section": "Contacts", "content": content}],
    )
    document = Document(str(tmp_path / "h.docx"))
    assert [text for _, text in _outline(tmp_path / "h.docx")][: len(before)] == before
    new = document.element.body[-2]
    assert (new.tag == qn("w:tbl")) == content.startswith("|")
    # Word shows two tables with nothing between them as one.
    assert len(document.element.body) == blocks + (2 if content.startswith("|") else 1)


def _two_widths(path: Path, columns: int = 1) -> None:
    """A first section 3 inches wide between its margins, and a last one of 9."""
    document = Document()
    document.add_paragraph("Narrow")
    document.add_paragraph("Break")
    document.add_section()
    _, last, holder = document.paragraphs
    last._p.get_or_add_pPr().append(holder._p.pPr.find(qn("w:sectPr")))
    holder._p.getparent().remove(holder._p)
    document.add_paragraph("Wide")
    for section, width in zip(document.sections, (3, 9), strict=True):
        section.left_margin = section.right_margin = Inches(0.5)
        section.page_width = Inches(width + 1)
    if columns > 1:
        cols = document.sections[0]._sectPr.find(qn("w:cols"))
        cols.set(qn("w:num"), str(columns))
        cols.set(qn("w:space"), "720")
    document.save(str(path))


@pytest.mark.parametrize("tool", ["AddDocumentImage", "AddDocumentChart", "table"])
@pytest.mark.parametrize(
    ("place", "columns", "inches"),
    [
        ({"after": "Narrow"}, 1, 3),
        ({"before": "Break"}, 1, 3),
        ({"after": "Narrow"}, 2, 1.25),
        ({"after": "Break"}, 1, 9),
        ({"after": "Wide"}, 1, 9),
        ({}, 1, 9),
    ],
)
def test_what_is_added_fits_the_section_it_goes_into(
    tmp_path: Path, tool: str, place: dict[str, str], columns: int, inches: float
) -> None:
    if tool != "table" and "before" in place:
        pytest.skip("a picture is only placed after")
    if tool == "table" and not place:
        pytest.skip("an insertion names its place")
    tools = _tools(tmp_path)
    path = tmp_path / "w.docx"
    _two_widths(path, columns)
    data = "| Item | " + "Long text " * 30 + "|\n| --- | --- |\n| X | 8 |"
    if tool == "table":
        operation = {"op": "insert", "content": data, **place}
        tools["EditDocumentStructure"](path="w.docx", operations=[operation])
        grid = Document(str(path)).element.xpath(".//w:gridCol/@w:w")
        width = sum(int(value) for value in grid) / 1440
    else:
        PIL.Image.new("RGB", (3000, 300)).save(tmp_path / "p.png", dpi=(200, 200))
        given = (
            {"image_path": "p.png"}
            if tool == "AddDocumentImage"
            else {"chart_type": "bar", "data": "| A | B |\n| --- | --- |\n| X | 8 |"}
        )
        tools[tool](path="w.docx", after_text=place.get("after", ""), **given)
        [extent] = Document(str(path)).element.xpath(".//wp:extent/@cx")
        width = int(extent) / 914400
    assert width == pytest.approx(inches, abs=0.02)


@pytest.mark.parametrize("track", [True, False])
@pytest.mark.parametrize("own", ["", "header", "footer", "blank"])
def test_a_template_keeps_the_page_frame_its_last_section_inherits(
    tmp_path: Path, own: str, track: bool
) -> None:
    template = Document()
    for number in range(3):
        if number:
            template.add_section()
        template.add_paragraph(f"Part {number}")
    first, second, last = template.sections
    first.header.paragraphs[0].text = "Old header"
    first.footer.paragraphs[0].text = "C17"
    first.first_page_footer.paragraphs[0].text = "First page"
    second.header.is_linked_to_previous = False
    second.header.paragraphs[0].text = "HARBOR 47"
    if own in ("header", "footer"):
        getattr(last, own).is_linked_to_previous = False
        getattr(last, own).paragraphs[0].text = "Own"
    elif own == "blank":
        last.header.is_linked_to_previous = False
    template.save(str(tmp_path / "t.docx"))
    tools = _tools(tmp_path)

    tools["WriteDocument"](
        path="r.docx", content="New text", template_path="t.docx", track_changes=track
    )

    saved = Document(str(tmp_path / "r.docx")).sections[-1]
    header, footer = {
        "": ("HARBOR 47", "C17"),
        "header": ("Own", "C17"),
        "footer": ("HARBOR 47", "Own"),
        "blank": ("", "C17"),
    }[own]
    assert (saved.header.paragraphs[0].text, saved.footer.paragraphs[0].text) == (header, footer)
    assert saved.first_page_footer.paragraphs[0].text == "First page"


@pytest.mark.parametrize("track", [True, False])
def test_a_new_comment_keeps_those_the_template_still_shows(tmp_path: Path, track: bool) -> None:
    tools = _tools(tmp_path)
    tools["WriteDocument"](
        path="t.docx",
        content="Crates {{comment: Count 81?}}\n\nBay {{comment: Which bay?}}",
        comment_author="Ana",
    )
    tools["WriteDocument"](
        path="r.docx",
        content="Seal {{comment: Check the label.}}",
        template_path="t.docx",
        track_changes=track,
        comment_author="Ben",
    )
    comments = tools["ReadDocumentReview"](path="r.docx")["comments"]
    new = ("Ben", "Check the label.", "Seal")
    old = [("Ana", "Count 81?"), ("Ana", "Which bay?")]
    found = [(c["author"], c["text"]) for c in comments]
    assert found == ([*old, new[:2]] if track else [new[:2]])
    assert comments[-1]["anchor"] == "Seal"
    assert len({c["id"] for c in comments}) == len(comments)
    if track:
        tools["RejectTrackedChanges"](path="r.docx")
        kept = tools["ReadDocumentReview"](path="r.docx")["comments"]
        assert [(c["text"], c["anchor"]) for c in kept[:2]] == [
            ("Count 81?", "Crates"),
            ("Which bay?", "Bay"),
        ]


def _field(instruction: list[str], shown: str) -> str:
    begin, split, end = (
        f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>' for kind in ("begin", "separate", "end")
    )
    said = "".join(f"<w:r><w:instrText>{part}</w:instrText></w:r>" for part in instruction)
    return f"{begin}{said}{split}<w:r><w:t>{shown}</w:t></w:r>{end}"


@pytest.mark.parametrize(
    ("field", "contents"),
    [
        (_field([" REF STOCK "], "37"), False),
        (_field([' HYPERLINK "https://a.example/TOC" '], "37"), False),
        (_field([" PAGEREF _Toc12 "], "37"), False),
        (_field([" TOC \\o "], "37"), True),
        (_field(["TO", "C \\o"], "37"), True),
        ('<w:fldSimple w:instr=" toc \\o "><w:r><w:t>37</w:t></w:r></w:fldSimple>', True),
        ('<w:fldSimple w:instr=" REF STOCK "><w:r><w:t>37</w:t></w:r></w:fldSimple>', False),
    ],
)
def test_only_a_contents_field_is_a_contents_list(
    tmp_path: Path, field: str, contents: bool
) -> None:
    tools = _tools(tmp_path)
    document = Document(str(tmp_path / "h.docx"))
    paragraph = document.add_paragraph("Available: ")._p
    for child in parse_xml(f"<w:p {nsdecls('w')}>{field}</w:p>"):
        paragraph.append(child)
    document.save(str(tmp_path / "h.docx"))

    view = tools["ReadDocument"](path="h.docx", view="structure")
    assert ("contents list" in view) == contents
    assert ("Available: 37" in view) == (not contents)
    assert summary(Document(str(tmp_path / "h.docx")))["contents_list"] == contents


@pytest.mark.parametrize("kind", ["paragraph", "table", "control", "inner table", "none"])
def test_the_structure_shows_what_a_header_and_a_footer_say(tmp_path: Path, kind: str) -> None:
    tools = _tools(tmp_path)
    document = Document()
    for part, text in (
        (document.sections[0].header, "Dept 7"),
        (document.sections[0].footer, "R2"),
    ):
        if kind == "paragraph":
            part.paragraphs[0].text = text
        elif kind == "control":
            part.paragraphs[0].text = text
            wrapped = parse_xml(f"<w:sdt {nsdecls('w')}><w:sdtPr/><w:sdtContent/></w:sdt>")
            part.paragraphs[0]._p.addprevious(wrapped)
            wrapped[1].append(part.paragraphs[0]._p)
        elif kind != "none":
            cell = part.add_table(1, 1, Inches(3)).cell(0, 0)
            if kind == "inner table":
                cell = cell.add_table(1, 1).cell(0, 0)
            cell.text = text
    document.save(str(tmp_path / "h.docx"))

    expected = ("", "") if kind == "none" else ("Dept 7", "R2")
    view = tools["ReadDocument"](path="h.docx", view="structure").splitlines()
    (last,) = [line for line in view if line.startswith("section 1:")]
    assert last.endswith("header: {}; footer: {}".format(*(e or "(none)" for e in expected)))
    said = summary(Document(str(tmp_path / "h.docx")))
    assert (said["header"], said["footer"]) == expected


def test_the_structure_lists_what_stands_in_a_content_control(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    document = Document(str(tmp_path / "h.docx"))
    held = (document.add_paragraph("Approved: 900")._p, document.add_table(2, 3)._tbl)
    wrapped = parse_xml(f"<w:sdt {nsdecls('w')}><w:sdtPr/><w:sdtContent/></w:sdt>")
    held[0].addprevious(wrapped)
    for element in held:
        wrapped[1].append(element)
    document.save(str(tmp_path / "h.docx"))
    view = tools["ReadDocument"](path="h.docx", view="structure")
    assert "Approved: 900" in view and "table 2x3" in view


def test_each_block_of_the_structure_stays_on_its_line(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    document = Document()
    document.add_paragraph("Line 1\nLine 2")
    cells = document.add_table(1, 2).rows[0].cells
    cells[0].text = "Left"
    cells[1].add_table(1, 1).cell(0, 0).text = "Signed\n2026"
    document.save(str(tmp_path / "h.docx"))
    view = tools["ReadDocument"](path="h.docx", view="structure").splitlines()
    assert "[Normal] Line 1 / Line 2" in view
    assert any(line.endswith("Left | Signed / 2026") for line in view)


# A Word file that doesn't define the styles the writer asks for by name.

_LISTS = "- pens\n- paper\n\n1. order\n2. pay\n\nThen:\n\n1. unpack"


def _numbering(level: str, *, bullet: bool = False, pstyle: str = "") -> str:
    kind = "bullet" if bullet else "decimal"
    return (
        f'<w:numbering xmlns:w="{_WORD}"><w:abstractNum w:abstractNumId="4"><w:lvl w:ilvl="0">'
        f'<w:start w:val="3"/><w:numFmt w:val="{kind}"/>{pstyle}<w:lvlText w:val="{level}"/>'
        '<w:pPr><w:ind w:left="900" w:hanging="300"/></w:pPr></w:lvl></w:abstractNum>'
        '<w:num w:numId="7"><w:abstractNumId w:val="4"/></w:num></w:numbering>'
    )


def _file_without_styles(
    path: Path, body: str = "", styles: str = "", numbering: str = "", normal: str = "Normal"
) -> Path:
    """A file as Word saves one: only the styles that were used."""
    paragraphs = body or "<w:p><w:r><w:t>Start</w:t></w:r></w:p>"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    parts = {
        "word/document.xml": f'<w:document xmlns:w="{_WORD}"><w:body>{paragraphs}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" '
        'w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
        "</w:body></w:document>",
        "word/styles.xml": f'<w:styles xmlns:w="{_WORD}"><w:style w:type="paragraph" w:default="1" '
        f'w:styleId="a"><w:name w:val="{normal}"/></w:style>{styles}</w:styles>',
    }
    if numbering:
        parts["word/numbering.xml"] = numbering
    names = {name: name.split("/")[1].split(".")[0] for name in parts}
    types = "".join(
        f'<Override PartName="/{name}" ContentType="{word}.'
        f'{"document.main" if kind == "document" else kind}+xml"/>'
        for name, kind in names.items()
    )
    links = "".join(
        f'<Relationship Id="r{i}" Type="{office}/{kind}" Target="{kind}.xml"/>'
        for i, kind in enumerate(k for k in names.values() if k != "document")
    )
    parts["[Content_Types].xml"] = (
        f'<Types xmlns="{package}/content-types"><Default Extension="rels" ContentType='
        f'"application/vnd.openxmlformats-package.relationships+xml"/>{types}</Types>'
    )
    parts["_rels/.rels"] = (
        f'<Relationships xmlns="{package}/relationships"><Relationship Id="r1" '
        f'Type="{office}/officeDocument" Target="word/document.xml"/></Relationships>'
    )
    parts["word/_rels/document.xml.rels"] = (
        f'<Relationships xmlns="{package}/relationships">{links}</Relationships>'
    )
    with ZipFile(path, "w", ZIP_DEFLATED) as out:
        for name, xml in parts.items():
            out.writestr(name, xml)
    return path


def _style(ident: str, name: str, ppr: str, extra: str = "") -> str:
    return (
        f'<w:style w:type="paragraph" w:customStyle="1" w:styleId="{ident}"><w:name '
        f'w:val="{name}"/>{extra}<w:basedOn w:val="a"/><w:pPr>{ppr}</w:pPr></w:style>'
    )


def _item(text: str, ppr: str) -> str:
    return f"<w:p><w:pPr>{ppr}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"


_IN_LIST = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="7"/></w:numPr>'


def _write(path: Path, content: str, how: str = "insert") -> Any:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(toolkit, "render_thumbnail", lambda *a, **k: (None, "off"))
        tools = {tool.__name__: tool for tool in build_document_tools(path.parent)}  # type: ignore[attr-defined]
        before = Document(str(path)).styles.element
        old = {s.get(qn("w:styleId")): s.xml for s in before.iterfind(qn("w:style"))}
        if how == "template":
            tools["WriteDocument"](path="out.docx", content=content, template_path=path.name)
            path = path.parent / "out.docx"
        else:
            place = [{"op": "insert", "after": "Start", "content": content}]
            tools["EditDocumentStructure"](
                path=path.name, operations=place, track_changes=how == "tracked"
            )
    document = Document(str(path))
    assert_wml_valid(document.element, "test")
    new = {s.style_id: s.element.xml for s in document.styles}
    assert {name: new[name] for name in old} == old
    return document


def _marker(document: Any, text: str) -> tuple[str, str, Any, str]:
    """An item's marker, kind, indent and list number, looked up as Word does."""
    paragraph = next(p for p in document.paragraphs if text in "".join(p._p.itertext()))
    sources = [paragraph._p]
    style = paragraph.style
    while style is not None:
        sources.append(style.element)
        style = style.base_style
    number = next(n for s in sources for n in s.xpath("./w:pPr/w:numPr/w:numId/@w:val"))
    numbering = document.part.numbering_part.element
    abstract = numbering.num_having_numId(int(number)).abstractNumId.val
    level = numbering.xpath(f"./w:abstractNum[@w:abstractNumId='{abstract}']/w:lvl[@w:ilvl='0']")[0]
    indent = level.xpath("./w:pPr/w:ind", namespaces={"w": _WORD})[0]
    return (
        level.xpath("./w:lvlText/@w:val", namespaces={"w": _WORD})[0],
        level.xpath("./w:numFmt/@w:val", namespaces={"w": _WORD})[0],
        (indent.get(qn("w:left")), indent.get(qn("w:hanging"))),
        number,
    )


@pytest.mark.parametrize("how", ["insert", "tracked", "template"])
def test_a_list_goes_into_a_document_without_list_styles(tmp_path: Path, how: str) -> None:
    document = _write(_file_without_styles(tmp_path / "a.docx"), _LISTS, how)

    assert _marker(document, "pens")[:3] == ("•", "bullet", ("360", "360"))
    assert _marker(document, "order")[:3] == ("%1.", "decimal", ("360", "360"))
    # The second numbered list starts again.
    assert _marker(document, "pay")[3] == _marker(document, "order")[3]
    assert _marker(document, "unpack")[3] != _marker(document, "order")[3]
    assert document.styles["List Bullet"].style_id == "ListBullet"


@pytest.mark.parametrize("how", ["insert", "template"])
def test_a_new_list_looks_like_the_ones_the_document_has(tmp_path: Path, how: str) -> None:
    body = "<w:p><w:r><w:t>Start</w:t></w:r></w:p>" + _item("old", _IN_LIST)
    path = _file_without_styles(tmp_path / "a.docx", body, numbering=_numbering("%1)"))
    document = _write(path, _LISTS, how)

    assert _marker(document, "order")[:3] == ("%1)", "decimal", ("900", "300"))
    assert _marker(document, "pens")[:3] == ("•", "bullet", ("900", "300"))
    if how == "insert":
        assert _marker(document, "old")[3] == "7"


@pytest.mark.parametrize(
    ("name", "aliases"),
    [("Aufzählungszeichen", ""), ("项目符号", ""), ("Firma", "List Bullet,Punkte")],
)
def test_the_documents_own_list_style_is_used(tmp_path: Path, name: str, aliases: str) -> None:
    extra = f'<w:aliases w:val="{aliases}"/>' if aliases else ""
    styles = _style("own", name, _IN_LIST, extra) + _style("two", f"{name} 2", _IN_LIST)
    path = _file_without_styles(
        tmp_path / "a.docx", styles=styles, numbering=_numbering("–", bullet=True)
    )
    document = _write(path, _LISTS)

    item = next(p for p in document.paragraphs if p.text == "pens")
    assert item.style.style_id == "own"
    assert _marker(document, "pens") == ("–", "bullet", ("900", "300"), "7")


def test_a_numbered_heading_is_not_taken_for_a_list(tmp_path: Path) -> None:
    numbered = f'{_IN_LIST}<w:outlineLvl w:val="0"/>'
    body = "<w:p><w:r><w:t>Start</w:t></w:r></w:p>" + _item("Scope", numbered)
    path = _file_without_styles(tmp_path / "a.docx", body, numbering=_numbering("%1."))
    document = _write(path, _LISTS)

    assert _marker(document, "order")[2] == ("360", "360")


@pytest.mark.parametrize("based", [False, True])
def test_a_numbered_heading_style_is_not_taken_for_a_list_style(
    tmp_path: Path, based: bool
) -> None:
    outline = '<w:outlineLvl w:val="0"/>'
    styles = _style("h", "Numbered Heading", _IN_LIST + outline)
    if based:
        styles = _style("base", "Titles", outline) + _style(
            "h", "Numbered Heading", _IN_LIST
        ).replace('w:basedOn w:val="a"', 'w:basedOn w:val="base"')
    path = _file_without_styles(tmp_path / "a.docx", styles=styles, numbering=_numbering("%1."))
    document = _write(path, _LISTS)

    assert next(p for p in document.paragraphs if p.text == "order").style.name == "List Number"


@pytest.mark.parametrize("how", ["insert", "tracked"])
def test_a_list_after_the_new_one_keeps_its_numbers(tmp_path: Path, how: str) -> None:
    body = "<w:p><w:r><w:t>Start</w:t></w:r></w:p>" + _item("old", _IN_LIST)
    styles = _style("own", "Nummerierung", _IN_LIST)
    path = _file_without_styles(tmp_path / "a.docx", body, styles, _numbering("%1)"))
    document = _write(path, _LISTS, how)

    # One definition is one count, whatever list number leads to it.
    numbering = document.part.numbering_part.element
    counts = {
        text: numbering.num_having_numId(int(_marker(document, text)[3])).abstractNumId.val
        for text in ("old", "order", "unpack")
    }
    assert counts["old"] == 4 and 4 not in (counts["order"], counts["unpack"])
    assert _marker(document, "order")[:3] == _marker(document, "old")[:3]


def test_a_numbered_paragraph_without_any_style_is_read(tmp_path: Path) -> None:
    body = "<w:p><w:r><w:t>Start</w:t></w:r></w:p>" + _item("old", _IN_LIST)
    path = _file_without_styles(tmp_path / "a.docx", body, numbering=_numbering("%1)"))
    with ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts["word/styles.xml"] = parts["word/styles.xml"].replace(b' w:default="1"', b"")
    with ZipFile(path, "w") as out:
        for name, data in parts.items():
            out.writestr(name, data)
    document = _write(path, _LISTS)

    assert _marker(document, "order")[0] == "%1)"


@pytest.mark.parametrize("content", ["Plain text", "# Costs\n\n- pens", "[TOC]\n\n# Costs"])
def test_a_style_without_a_name_does_not_stop_an_edit(tmp_path: Path, content: str) -> None:
    styles = '<w:style w:type="paragraph" w:styleId="x"><w:basedOn w:val="a"/></w:style>'
    document = _write(_file_without_styles(tmp_path / "a.docx", styles=styles), content)

    assert len(document.paragraphs) > 1


def test_a_style_id_with_an_ampersand_is_kept(tmp_path: Path) -> None:
    styles = _style("R&amp;D", "Research", _IN_LIST)
    body = "<w:p><w:r><w:t>Start</w:t></w:r></w:p>" + _item("old", '<w:pStyle w:val="R&amp;D"/>')
    path = _file_without_styles(tmp_path / "a.docx", body, styles, _numbering("%1)"))
    document = _write(path, _LISTS)

    assert document.styles["List Number"].base_style.style_id == "R&D"


def test_a_list_style_without_a_marker_gets_one(tmp_path: Path) -> None:
    styles = _style("b", "List Bullet", "") + _style("n", "List Number", "")
    document = _write(_file_without_styles(tmp_path / "a.docx", styles=styles), _LISTS)

    assert next(p for p in document.paragraphs if p.text == "pens").style.style_id == "b"
    assert _marker(document, "pens")[:2] == ("•", "bullet")
    assert _marker(document, "order")[:2] == ("%1.", "decimal")
    assert _marker(document, "unpack")[3] != _marker(document, "order")[3]


def test_a_first_line_indent_in_characters_does_not_move_the_items(tmp_path: Path) -> None:
    path = _file_without_styles(tmp_path / "a.docx")
    with ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts["word/styles.xml"] = parts["word/styles.xml"].replace(
        b"</w:style>",
        b'<w:pPr><w:ind w:firstLineChars="200" w:firstLine="420"/></w:pPr></w:style>',
        1,
    )
    with ZipFile(path, "w") as out:
        for name, data in parts.items():
            out.writestr(name, data)
    document = _write(path, _LISTS)

    indent = document.styles["List Bullet"].element.xpath("./w:pPr/w:ind")[0]
    assert indent.get(qn("w:firstLineChars")) == "0"


@pytest.mark.parametrize("how", ["insert", "tracked", "template"])
def test_headings_and_a_table_go_into_a_document_without_their_styles(
    tmp_path: Path, how: str
) -> None:
    heading = _style("h", "heading 1", '<w:outlineLvl w:val="0"/>').replace(
        "</w:style>", '<w:rPr><w:color w:val="AA0000"/></w:rPr></w:style>'
    )
    path = _file_without_styles(tmp_path / "a.docx", styles=heading, normal="Standard")
    document = _write(path, "## Costs\n\n| Item | Price |\n|---|---|\n| Pen | 2 |", how)

    style = document.styles["Heading 2"]
    assert style.element.xpath("./w:pPr/w:outlineLvl/@w:val") == ["1"]
    assert str(style.font.color.rgb) == "AA0000" and style.font.size.pt == 13
    assert style.base_style.name == "Standard"
    assert document.tables[0].style.name == "Table Grid"


def test_a_heading_style_under_another_name_is_used(tmp_path: Path) -> None:
    styles = _style("u", "Überschrift 2", '<w:outlineLvl w:val="1"/>')
    document = _write(_file_without_styles(tmp_path / "a.docx", styles=styles), "## Costs")

    assert next(p for p in document.paragraphs if p.text == "Costs").style.style_id == "u"
    assert not any(re.match("Heading", s.name) for s in document.styles)
