"""EditDocumentStructure: structural edits to an existing Word file, everything else untouched."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import PIL.Image
import pytest
from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches

from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.docx._structure import summary

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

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
