"""Every edit of a Word paragraph's text finds its place through one map of its characters, keeps
the formatting and everything beside that place, and is refused when the saved file differs."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from lxml import etree

from coscribe.tools import build_file_tools
from coscribe.tools.office.docx import DocxToolkit, build_docx_tools
from coscribe.tools.office.docx._edit_text import without_markdown


def _tools(root: Path) -> dict[str, Callable[..., Any]]:
    office = build_docx_tools(DocxToolkit(root))
    return {tool.__name__: tool for tool in build_file_tools(root, office_tools=office)}


def _report(root: Path) -> Path:
    document = Document()
    document.add_heading("Quarterly report", level=1)
    paragraph = document.add_paragraph()
    paragraph.add_run("Revenue").bold = True
    paragraph.add_run(" grew by a third in the north.")
    document.add_paragraph("The north led again; the north always leads.")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "North total"
    path = root / "report.docx"
    document.save(str(path))
    return path


def _paragraphs(path: Path) -> list[Any]:
    return list(Document(str(path)).paragraphs)


def _read_then(root: Path) -> dict[str, Callable[..., Any]]:
    tools = _tools(root)
    tools["Read"](path="report.docx")
    return tools


def test_edit_replaces_a_word_and_keeps_the_runs_around_it(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)

    result = tools["Edit"](path="report.docx", old_text="by a third", new_text="by half")

    assert result["replacements"] == 1
    runs = _paragraphs(path)[1].runs
    assert "".join(run.text for run in runs) == "Revenue grew by half in the north."
    assert runs[0].text == "Revenue" and runs[0].bold
    assert not any(run.bold for run in runs[1:])


def test_a_changed_bold_word_stays_bold(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text="Revenue grew", new_text="Sales grew")

    runs = _paragraphs(path)[1].runs
    assert runs[0].text == "Sales" and runs[0].bold
    assert "".join(run.text for run in runs).startswith("Sales grew by a third")


def test_an_inserted_word_lands_in_the_runs_formatting(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text="in the north", new_text="in the far north")

    assert _paragraphs(path)[1].text == "Revenue grew by a third in the far north."


def test_markdown_marks_copied_from_read_still_match(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)

    result = tools["Edit"](
        path="report.docx", old_text="# Quarterly report", new_text="# Annual report"
    )

    assert _paragraphs(path)[0].text == "Annual report"
    assert _paragraphs(path)[0].style.name == "Heading 1"
    assert "markdown" in str(result["note"])


def test_an_ambiguous_old_text_is_refused_and_replace_all_changes_every_one(
    tmp_path: Path,
) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)

    with pytest.raises(ValueError) as ambiguous:
        tools["Edit"](path="report.docx", old_text="the north", new_text="the south")
    assert str(ambiguous.value) == (
        "old_text appears 2 times in the document: add surrounding text from the same "
        "paragraph to make it unique, or set replace_all."
    )
    result = tools["Edit"](
        path="report.docx", old_text="north", new_text="northern region", replace_all=True
    )

    assert result["replacements"] == 3
    assert _paragraphs(path)[2].text == (
        "The northern region led again; the northern region always leads."
    )


def test_a_table_cell_is_edited_too(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text="North total", new_text="North subtotal")

    assert Document(str(path)).tables[0].cell(0, 0).text == "North subtotal"


def test_text_across_paragraphs_or_missing_is_refused_by_what_to_do(tmp_path: Path) -> None:
    _report(tmp_path)
    tools = _read_then(tmp_path)

    with pytest.raises(ValueError) as across:
        tools["Edit"](path="report.docx", old_text="Quarterly report\n\nRevenue", new_text="Report")
    with pytest.raises(ValueError) as missing:
        tools["Edit"](path="report.docx", old_text="Profit", new_text="Loss")

    assert str(across.value) == (
        "old_text spans more than one paragraph; in a Word file an edit changes text inside "
        "one paragraph. Make one edit per paragraph (MultiEdit), or use EditDocumentStructure "
        "to add or remove paragraphs."
    )
    assert str(missing.value) == (
        "old_text was not found in the document. Give the text of one paragraph as Read shows "
        "it, without markdown marks such as #, ** or |."
    )


def test_multiedit_applies_all_or_nothing(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)
    before = path.read_bytes()

    with pytest.raises(ValueError, match="edit 1's old_text was not found"):
        tools["MultiEdit"](
            path="report.docx",
            edits=[
                {"old_text": "Quarterly", "new_text": "Annual"},
                {"old_text": "Profit", "new_text": "Loss"},
            ],
        )
    assert path.read_bytes() == before
    tools["MultiEdit"](
        path="report.docx",
        edits=[
            {"old_text": "Quarterly", "new_text": "Annual"},
            {"old_text": "Annual report", "new_text": "Annual review"},
        ],
    )
    assert _paragraphs(path)[0].text == "Annual review"


def test_a_word_file_must_be_read_first_and_edits_chain(tmp_path: Path) -> None:
    _report(tmp_path)
    tools = _tools(tmp_path)

    with pytest.raises(ValueError, match="before changing it"):
        tools["Edit"](path="report.docx", old_text="Quarterly", new_text="Annual")
    tools["Read"](path="report.docx")
    tools["Edit"](path="report.docx", old_text="Quarterly", new_text="Annual")
    tools["Edit"](path="report.docx", old_text="Annual", new_text="Yearly")


def test_a_word_file_changed_since_its_read_is_refused(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)
    document = Document(str(path))
    document.add_paragraph("Added elsewhere.")
    document.save(str(path))

    with pytest.raises(ValueError, match="changed since"):
        tools["Edit"](path="report.docx", old_text="Quarterly", new_text="Annual")


def test_a_text_file_is_still_edited_as_text(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_text("# Notes\n", encoding="utf-8")
    tools = _tools(tmp_path)
    tools["Read"](path="notes.md")

    tools["Edit"](path="notes.md", old_text="# Notes", new_text="# Minutes")

    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "# Minutes\n"


@pytest.mark.parametrize("track_changes", [True, False])
def test_replace_document_text_puts_an_inserted_word_in_its_place(
    tmp_path: Path, track_changes: bool
) -> None:
    path = _report(tmp_path)
    tools = {tool.__name__: tool for tool in build_docx_tools(DocxToolkit(tmp_path))}

    tools["ReplaceDocumentText"](
        path="report.docx",
        find="in the north",
        replace="in the far north",
        track_changes=track_changes,
    )
    tools["AcceptTrackedChanges"](path="report.docx")

    assert Document(str(path)).paragraphs[1].text == "Revenue grew by a third in the far north."


@pytest.mark.parametrize(
    ("markdown", "plain"),
    [
        ("## Results", "Results"),
        ("- **Revenue** grew", "Revenue grew"),
        ("1. `code` and _soft_ words", "code and soft words"),
        ("snake\\_case stays", "snake_case stays"),
        ("file_name_here", "file_name_here"),
    ],
)
def test_read_markdown_marks_are_left_out(markdown: str, plain: str) -> None:
    assert without_markdown(markdown) == plain


def test_a_plain_match_has_no_note_and_literal_marks_are_text(tmp_path: Path) -> None:
    document = Document()
    document.add_paragraph("The price is **not** final.")
    document.add_paragraph("one cat, two cat, three cat")
    document.save(str(tmp_path / "report.docx"))
    tools = _read_then(tmp_path)

    result = tools["Edit"](path="report.docx", old_text="**not** final", new_text="not final")
    tools["Edit"](path="report.docx", old_text="cat", new_text="dog", replace_all=True)

    assert "note" not in result
    paragraphs = _paragraphs(tmp_path / "report.docx")
    assert paragraphs[0].text == "The price is not final."
    assert paragraphs[1].text == "one dog, two dog, three dog"


@pytest.mark.parametrize(
    ("edits", "message"),
    [
        ([], "edits needs at least one {old_text, new_text} edit."),
        ([{"old_text": "  ", "new_text": "x"}], "old_text is empty."),
        (
            [{"old_text": "Quarterly", "new_text": "Annual"}, {"old_text": "Revenue"}],
            'edit 1\'s new_text is missing (to delete the text, pass "").',
        ),
        (
            [{"old_text": "Quarterly", "new_text": "Quarterly"}],
            "old_text and its new_text are identical -- nothing to change.",
        ),
    ],
)
def test_a_malformed_edit_is_refused_by_name(
    tmp_path: Path, edits: list[dict[str, str]], message: str
) -> None:
    _report(tmp_path)
    tools = _read_then(tmp_path)

    with pytest.raises(ValueError) as refused:
        tools["MultiEdit"](path="report.docx", edits=edits)

    assert str(refused.value) == message


def _one_paragraph(root: Path, build: Callable[[Any], None]) -> Path:
    document = Document()
    build(document.add_paragraph())
    path = root / "report.docx"
    document.save(str(path))
    return path


def test_a_tab_in_the_edited_run_stays(tmp_path: Path) -> None:
    def build(paragraph: Any) -> None:
        run = paragraph.add_run("Hello")
        run.add_tab()
        run.add_text("World")

    path = _one_paragraph(tmp_path, build)
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text="Hello", new_text="Hi")

    assert _paragraphs(path)[0].text == "Hi\tWorld"


def test_replace_all_where_whitespace_merges_replaces_each_match(tmp_path: Path) -> None:
    path = _one_paragraph(tmp_path, lambda paragraph: paragraph.add_run("x aa"))
    tools = _read_then(tmp_path)

    result = tools["Edit"](path="report.docx", old_text="a", new_text=" a", replace_all=True)

    assert result["replacements"] == 2
    assert _paragraphs(path)[0].text.count("a") == 2
    assert _paragraphs(path)[0].text.split() == ["x", "a", "a"]


@pytest.mark.parametrize("old_text", ["# ", "​"])
def test_text_that_is_empty_once_normalized_is_refused(tmp_path: Path, old_text: str) -> None:
    _report(tmp_path)
    tools = _read_then(tmp_path)

    with pytest.raises(ValueError, match="old_text is empty"):
        tools["Edit"](path="report.docx", old_text=old_text, new_text="x")


def test_a_tracked_insertion_keeps_the_bold_word_it_takes_along(tmp_path: Path) -> None:
    def build(paragraph: Any) -> None:
        paragraph.add_run("north").bold = True
        paragraph.add_run(" today")

    path = _one_paragraph(tmp_path, build)
    tools = {tool.__name__: tool for tool in build_docx_tools(DocxToolkit(tmp_path))}

    tools["ReplaceDocumentText"](path="report.docx", find="north", replace="far north")
    tools["AcceptTrackedChanges"](path="report.docx")

    runs = _paragraphs(path)[0].runs
    assert "".join(run.text for run in runs) == "far north today"
    assert all(run.bold for run in runs if "north" in run.text)


def test_an_edit_waits_for_the_file_and_rechecks_it(tmp_path: Path) -> None:
    import threading

    from coscribe.tools._file_locks import file_lock

    path = _report(tmp_path)
    tools = _read_then(tmp_path)
    errors: list[Exception] = []

    def edit() -> None:
        try:
            tools["Edit"](path="report.docx", old_text="Quarterly", new_text="Annual")
        except ValueError as exc:
            errors.append(exc)

    with file_lock(path.resolve()):
        worker = threading.Thread(target=edit)
        worker.start()
        worker.join(0.3)
        assert worker.is_alive()
        document = Document(str(path))
        document.add_paragraph("Changed by another writer.")
        document.save(str(path))
    worker.join(10)

    assert errors and "changed since" in str(errors[0])


def test_a_word_left_alone_between_two_changes_keeps_its_run(tmp_path: Path) -> None:
    def build(paragraph: Any) -> None:
        paragraph.add_run("red ")
        paragraph.add_run("important").bold = True
        paragraph.add_run(" blue")

    path = _one_paragraph(tmp_path, build)
    tools = _read_then(tmp_path)

    tools["Edit"](
        path="report.docx", old_text="red important blue", new_text="green important black"
    )

    runs = _paragraphs(path)[0].runs
    assert "".join(run.text for run in runs) == "green important black"
    assert [run.text for run in runs if run.bold] == ["important"]


def _tabbed(paragraph: Any) -> None:
    run = paragraph.add_run("Account")
    run.add_tab()
    run.add_text("Number")


def test_a_tab_is_a_boundary_a_match_can_not_join_across(tmp_path: Path) -> None:
    _one_paragraph(tmp_path, _tabbed)
    tools = _read_then(tmp_path)

    with pytest.raises(ValueError, match="not found"):
        tools["Edit"](path="report.docx", old_text="AccountNumber", new_text="Reference")


@pytest.mark.parametrize(
    ("new_text", "after"),
    [("Reference Number", "Reference\tNumber"), ("Reference", "Reference")],
)
def test_text_around_a_tab_is_found_with_a_space_and_the_tab_stays_unless_replaced(
    tmp_path: Path, new_text: str, after: str
) -> None:
    path = _one_paragraph(tmp_path, _tabbed)
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text="Account Number", new_text=new_text)

    assert _paragraphs(path)[0].text == after


@pytest.mark.parametrize("spaces", ["  ", "   "])
def test_a_trailing_space_takes_the_whole_run_of_whitespace(tmp_path: Path, spaces: str) -> None:
    path = _one_paragraph(tmp_path, lambda paragraph: paragraph.add_run(f"old{spaces}tail"))
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text="old ", new_text="")

    assert _paragraphs(path)[0].text == "tail"


@pytest.mark.parametrize(
    ("old_text", "new_text", "after"),
    [
        ("old ", "new word", "new\tword"),
        ("Account Number", "Account and Number", "Account\tand Number"),
    ],
)
def test_text_inserted_beside_a_tab_lands_on_the_side_meant(
    tmp_path: Path, old_text: str, new_text: str, after: str
) -> None:
    def build(paragraph: Any) -> None:
        if old_text == "old ":
            paragraph.add_run("old").add_tab()
        else:
            _tabbed(paragraph)

    path = _one_paragraph(tmp_path, build)
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text=old_text, new_text=new_text)

    assert _paragraphs(path)[0].text == after


@pytest.mark.parametrize(
    ("old_text", "new_text", "after"),
    [(" Total", "Grand Total", "Grand\tTotal"), ("Total", "Grand Total", "\tGrand Total")],
)
def test_text_inserted_at_a_leading_tab_lands_on_the_side_meant(
    tmp_path: Path, old_text: str, new_text: str, after: str
) -> None:
    def build(paragraph: Any) -> None:
        run = paragraph.add_run()
        run.add_tab()
        run.add_text("Total")

    path = _one_paragraph(tmp_path, build)
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text=old_text, new_text=new_text)

    assert _paragraphs(path)[0].text == after


def test_text_emptied_by_one_edit_does_not_shift_the_next(tmp_path: Path) -> None:
    path = _report(tmp_path)
    tools = _read_then(tmp_path)

    tools["MultiEdit"](
        path="report.docx",
        edits=[
            {"old_text": "Revenue grew", "new_text": "grew"},
            {"old_text": "grew by", "new_text": "rose by"},
        ],
    )

    assert _paragraphs(path)[1].text == "rose by a third in the north."


def test_text_in_a_hyperlink_and_a_tracked_insertion_is_edited(tmp_path: Path) -> None:
    from docx import Document
    from docx.oxml import parse_xml

    document = Document()
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    document.add_paragraph("See ")
    paragraph = document.paragraphs[0]._p
    paragraph.append(parse_xml(f"<w:hyperlink {w}><w:r><w:t>the site</w:t></w:r></w:hyperlink>"))
    paragraph.append(
        parse_xml(
            f'<w:ins {w} w:id="9" w:author="A" w:date="2026-01-01T00:00:00Z">'
            '<w:r><w:t xml:space="preserve"> for more</w:t></w:r></w:ins>'
        )
    )
    path = tmp_path / "report.docx"
    document.save(str(path))
    tools = _read_then(tmp_path)

    tools["Edit"](path="report.docx", old_text="the site for more", new_text="our site for all")

    texts = [
        t.text
        for t in Document(str(path)).element.body.iter(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
        )
    ]
    assert "".join(texts) == "See our site for all"


_FIELD = '<w:r><w:fldChar w:fldCharType="{}"/></w:r>'
_VALUE = (
    _FIELD.format("begin")
    + "<w:r><w:instrText> DOCPROPERTY Title </w:instrText></w:r>"
    + _FIELD.format("separate")
    + "<w:r><w:t>4857</w:t></w:r>"
    + _FIELD.format("end")
)
_SIMPLE = '<w:fldSimple w:instr=" PAGE "><w:r><w:t>4857</w:t></w:r></w:fldSimple>'
_CONTROL = (
    '<w:sdt><w:sdtPr><w:tag w:val="client"/></w:sdtPr>'
    "<w:sdtContent><w:r><w:t>4857</w:t></w:r></w:sdtContent></w:sdt>"
)
_PENDING = '<w:ins w:id="71" w:author="Finance" w:date="2026-01-02T00:00:00Z">{}</w:ins>'
_BOLD = "<w:rPr><w:b/></w:rPr>"

# Each holds "Due 40" once, and an amount the edit must not touch.
CONTENT = {
    "one text": "<w:r><w:t>Due 40, paid 15.</w:t></w:r>",
    "several texts": "<w:r><w:t>Due 4</w:t><w:t>0, pai</w:t><w:t>d 15.</w:t></w:r>",
    "tab": f"<w:r>{_BOLD}<w:t>Due 40</w:t><w:tab/><w:t>Paid 15.</w:t></w:r>",
    "tab before": "<w:r><w:tab/><w:t>Due 40</w:t></w:r><w:r><w:t> Paid 15.</w:t></w:r>",
    "break": "<w:r><w:t>Paid 15.</w:t><w:br/><w:t>Due 40, net</w:t></w:r>",
    "hyphen": "<w:r><w:t>INV</w:t><w:noBreakHyphen/><w:t>15 Due 40, net</w:t></w:r>",
    "picture": "<w:r><w:t>Paid 15. Due 40</w:t><w:pict/><w:t>, net</w:t></w:r>",
    "picture before": "<w:r><w:pict/><w:t>Due 40, paid 15.</w:t></w:r>",
    "symbol": '<w:r><w:t>Due 40</w:t><w:sym w:font="Wingdings" w:char="F0FC"/></w:r>',
    "field after": f"<w:r><w:t>Due 40</w:t></w:r>{_VALUE}<w:r><w:t>, paid 15.</w:t></w:r>",
    "field before": f"{_VALUE}<w:r><w:t>Due 40, paid 15.</w:t></w:r>",
    "simple field": f"<w:r><w:t>Paid 15. Due 40</w:t></w:r>{_SIMPLE}<w:r><w:t>.</w:t></w:r>",
    "content control": f"{_CONTROL}<w:r><w:t>Due 40, paid 15.</w:t></w:r>",
    "link": '<w:hyperlink w:anchor="terms"><w:r><w:t>Due 40, paid 15.</w:t></w:r></w:hyperlink>',
    "smart tag": '<w:smartTag w:element="x"><w:r><w:t>Due 40, paid 15.</w:t></w:r></w:smartTag>',
    "two looks": f"<w:r>{_BOLD}<w:t>Due 4</w:t></w:r><w:r><w:t>0, paid 15.</w:t></w:r>",
    "bookmark": '<w:r><w:t>Due 4</w:t></w:r><w:bookmarkStart w:id="8" w:name="k"/>'
    '<w:r><w:t>0, paid 15.</w:t></w:r><w:bookmarkEnd w:id="8"/>',
    "deleted text": '<w:r><w:t>Due 4</w:t></w:r><w:del w:id="9" w:author="Finance"><w:r>'
    "<w:delText>7</w:delText></w:r></w:del><w:r><w:t>0, paid 15.</w:t></w:r>",
    "pending insertion": "<w:r><w:t>Terms. </w:t></w:r>"
    + _PENDING.format("<w:r><w:t>Due 40, paid 15.</w:t></w:r>"),
}

Edit = Callable[[DocxToolkit], Any]
OPERATIONS: dict[str, tuple[str, Edit]] = {}
for _tracked in (True, False):
    _how = "tracked" if _tracked else "direct"
    OPERATIONS |= {
        f"insert {_how}": (
            "40.75",
            lambda t, k=_tracked: t.insert_docx_text("a.docx", ".75", "Due 40", track_changes=k),
        ),
        f"insert a line {_how}": (
            "40\nEUR\tnet",
            lambda t, k=_tracked: t.insert_docx_text(
                "a.docx", "\r\nEUR\tnet", "Due 40", track_changes=k
            ),
        ),
        f"delete {_how}": (
            "",
            lambda t, k=_tracked: t.delete_docx_text("a.docx", "40", track_changes=k),
        ),
        f"replace {_how}": (
            "3.5",
            lambda t, k=_tracked: t.replace_docx_text(
                "a.docx", "Due 40", "Due 3.5", track_changes=k
            ),
        ),
        f"replace with two lines {_how}": (
            "3\n5",
            lambda t, k=_tracked: t.replace_docx_text("a.docx", "40", "3\n5", track_changes=k),
        ),
    }
OPERATIONS |= {
    "Edit": (
        "3.5",
        lambda t: t.edit_docx_text("a.docx", [{"old_text": "Due 40", "new_text": "Due 3.5"}]),
    ),
    "Edit with two lines": (
        "3\n5",
        lambda t: t.edit_docx_text("a.docx", [{"old_text": "40", "new_text": "3\n5"}]),
    ),
    "MultiEdit": (
        "3.55",
        lambda t: t.edit_docx_text(
            "a.docx",
            [
                {"old_text": "Due 40", "new_text": "Due 3.5"},
                {"old_text": "3.5", "new_text": "3.55"},
            ],
        ),
    ),
}


def _write(root: Path, content: str) -> Path:
    document = Document()
    document.element.body.insert(0, parse_xml(f"<w:p {nsdecls('w')}>{content}</w:p>"))
    document.add_paragraph("Neighbour 15.")
    path = root / "a.docx"
    document.save(str(path))
    return path


def _markup(element: Any) -> bytes:
    return etree.tostring(element, method="c14n", exclusive=True, with_tail=False)


def _content(path: Path) -> list[tuple[str, bytes]]:
    """Each character and object of the first paragraph in the file's own order. Written apart
    from the map under test."""
    paragraph = Document(str(path)).element.body[0]
    shown = {qn("w:tab"): "\t", qn("w:br"): "\n"}
    plumbing = {qn(f"w:{n}") for n in ("p", "r", "rPr", "b", "rStyle", "ins", "sdtContent")}
    wrappers = {qn("w:hyperlink"), qn("w:smartTag")}
    out: list[tuple[str, bytes]] = []
    for element in paragraph.iter():
        if element.tag in plumbing:
            continue
        run = next(element.iterancestors(qn("w:r")), None)
        look = run.find(qn("w:rPr")) if run is not None else None
        style = _markup(look) if look is not None else b""
        if element.tag == qn("w:t"):
            out += [(ch, style) for ch in element.text or ""]
        elif element.tag in shown:
            out.append((shown[element.tag], style))
        elif element.tag in wrappers:
            out.append(("", repr((element.tag, *element.attrib.items())).encode()))
        else:
            out.append(("", _markup(element)))
    return out


def _text(content: list[tuple[str, bytes]]) -> str:
    return "".join(ch for ch, _ in content)


def _expected(before: list[tuple[str, bytes]], new: str) -> tuple[str, list[tuple[str, bytes]]]:
    """The text to expect, and everything but the "40" that must be as it was."""
    letters = [i for i, (ch, _) in enumerate(before) if ch]
    at = _text(before).index("40")
    gone = set(letters[at : at + 2]) if not new.startswith("40") else set()
    text = _text(before).replace("40", new)
    return text, [item for i, item in enumerate(before) if i not in gone]


def _without_new(
    after: list[tuple[str, bytes]], before_text: str, new: str
) -> list[tuple[str, bytes]]:
    added = new.removeprefix("40")
    at = before_text.index("40") + len(new) - len(added)
    letters = [i for i, (ch, _) in enumerate(after) if ch]
    mine = set(letters[at : at + len(added)])
    return [item for i, item in enumerate(after) if i not in mine]


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("content", CONTENT)
def test_an_edit_changes_the_named_text_and_nothing_beside_it(
    tmp_path: Path, content: str, operation: str
) -> None:
    path = _write(tmp_path, CONTENT[content])
    before, original = _content(path), path.read_bytes()
    new, edit = OPERATIONS[operation]
    toolkit = DocxToolkit(tmp_path)

    if content == "pending insertion" and "tracked" in operation and "insert" not in operation:
        with pytest.raises(ValueError, match="existing w:ins"):
            edit(toolkit)
        assert path.read_bytes() == original
        return
    result = edit(toolkit)

    assert result["receipt"]["collateral"] == []
    edited = path.read_bytes()
    text, rest = _expected(before, new)
    if operation.endswith("tracked"):
        toolkit.reject_docx_tracked_changes("a.docx", author="Coscribe")
        assert _content(path) == before
        path.write_bytes(edited)
        toolkit.accept_docx_tracked_changes("a.docx", author="Coscribe")
    after = _content(path)
    assert _text(after) == text
    assert _without_new(after, _text(before), new) == rest


@pytest.mark.parametrize("content", CONTENT)
def test_a_comment_marks_exactly_the_words_it_is_about(tmp_path: Path, content: str) -> None:
    path = _write(tmp_path, CONTENT[content])
    before = _content(path)

    DocxToolkit(tmp_path).edit_docx_review(
        "a.docx", [{"op": "comment", "on": "Due 40", "text": "Approved"}]
    )

    after = _content(path)
    marks = [i for i, (_, what) in enumerate(after) if b"<w:comment" in what[:12]]
    start, end, reference = marks
    assert _text(after[start:end]) == "Due 40"
    assert [item for i, item in enumerate(after) if i not in marks] == before
    assert DocxToolkit(tmp_path).read_docx_review("a.docx")["comments"][0]["anchor"] == "Due 40"


BETWEEN = {
    "tab": "<w:r><w:t>Order</w:t><w:tab/><w:t>received</w:t></w:r>",
    "break": "<w:r><w:t>Order</w:t><w:br/><w:t>received</w:t></w:r>",
    "field": f"<w:r><w:t>Order</w:t></w:r>{_VALUE}<w:r><w:t>received</w:t></w:r>",
    "simple field": f"<w:r><w:t>Order</w:t></w:r>{_SIMPLE}<w:r><w:t>received</w:t></w:r>",
    "content control": f"<w:r><w:t>Order</w:t></w:r>{_CONTROL}<w:r><w:t>received</w:t></w:r>",
}
_ACROSS: dict[str, Edit] = {
    "insert": lambda t: t.insert_docx_text("a.docx", "x", "Orderreceived"),
    "delete": lambda t: t.delete_docx_text("a.docx", "Orderreceived"),
    "replace": lambda t: t.replace_docx_text("a.docx", "Orderreceived", "x"),
    "Edit": lambda t: t.edit_docx_text("a.docx", [{"old_text": "Orderreceived", "new_text": "x"}]),
    "comment": lambda t: t.edit_docx_review(
        "a.docx", [{"op": "comment", "on": "Orderreceived", "text": "x"}]
    ),
}


@pytest.mark.parametrize("operation", _ACROSS)
@pytest.mark.parametrize("between", BETWEEN)
def test_words_that_do_not_stand_together_are_not_found_as_one(
    tmp_path: Path, between: str, operation: str
) -> None:
    """Bug 238."""
    path = _write(tmp_path, BETWEEN[between])
    original = path.read_bytes()

    with pytest.raises(ValueError, match="not found|appear 0 times"):
        _ACROSS[operation](DocxToolkit(tmp_path))

    assert path.read_bytes() == original


@pytest.mark.parametrize("track_changes", [True, False])
@pytest.mark.parametrize("between", ["field", "simple field", "content control"])
def test_the_value_of_a_field_is_not_edited_away(
    tmp_path: Path, between: str, track_changes: bool
) -> None:
    path = _write(tmp_path, BETWEEN[between])
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)

    with pytest.raises(ValueError, match="non-text|does not change"):
        toolkit.delete_docx_text("a.docx", "Order4857received", track_changes=track_changes)
    with pytest.raises(ValueError, match="non-text|does not change"):
        toolkit.edit_docx_text("a.docx", [{"old_text": "Order4857received", "new_text": "x"}])

    assert path.read_bytes() == original


@pytest.mark.parametrize("track_changes", [True, False])
@pytest.mark.parametrize("between", ["field", "simple field", "content control"])
def test_a_fields_value_alone_is_refused_by_name(
    tmp_path: Path, between: str, track_changes: bool
) -> None:
    path = _write(tmp_path, BETWEEN[between])
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)

    for change in (
        lambda: toolkit.replace_docx_text("a.docx", "4857", "12", track_changes=track_changes),
        lambda: toolkit.delete_docx_text("a.docx", "4857", track_changes=track_changes),
        lambda: toolkit.insert_docx_text("a.docx", "0", "48", "57", track_changes=track_changes),
        lambda: toolkit.edit_docx_text("a.docx", [{"old_text": "4857", "new_text": "12"}]),
    ):
        with pytest.raises(ValueError, match="value of a field|content control"):
            change()

    assert path.read_bytes() == original


@pytest.mark.parametrize("track_changes", [True, False])
def test_the_text_of_a_link_made_as_a_field_is_edited(tmp_path: Path, track_changes: bool) -> None:
    link = _VALUE.replace("DOCPROPERTY Title", 'HYPERLINK "https://example.org"')
    path = _write(tmp_path, link)
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text("a.docx", "4857", "our terms", track_changes=track_changes)
    toolkit.accept_docx_tracked_changes("a.docx")

    after = _content(path)
    assert _text(after) == "our terms"
    assert sum(b"fldChar" in what for _, what in after) == 3


def test_text_beside_a_field_is_edited_with_the_value_in_the_request(tmp_path: Path) -> None:
    path = _write(tmp_path, f"<w:r><w:t>Order </w:t></w:r>{_VALUE}<w:r><w:t> received</w:t></w:r>")
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text(
        "a.docx", "Order 4857 received", "Order 4857 confirmed", track_changes=False
    )

    after = _content(path)
    assert _text(after) == "Order 4857 confirmed"
    assert sum(b"fldChar" in what for _, what in after) == 3


@pytest.mark.parametrize("track_changes", [True, False])
@pytest.mark.parametrize("content", ["field after", "simple field", "content control"])
def test_text_inserted_after_a_field_stands_outside_it(
    tmp_path: Path, content: str, track_changes: bool
) -> None:
    path = _write(tmp_path, CONTENT[content])
    toolkit = DocxToolkit(tmp_path)

    toolkit.insert_docx_text("a.docx", " (est.)", "4857", track_changes=track_changes)

    paragraph = Document(str(path)).element.body[0]
    text = next(t for t in paragraph.iter(qn("w:t")) if t.text == " (est.)")
    assert not [a for a in text.iterancestors() if a.tag in (qn("w:sdt"), qn("w:fldSimple"))]
    before = [e.get(qn("w:fldCharType")) for e in text.xpath("preceding::w:fldChar")]
    assert before == (["begin", "separate", "end"] if content == "field after" else [])


def test_a_match_in_a_fields_value_does_not_make_the_text_ambiguous(tmp_path: Path) -> None:
    path = _write(tmp_path, f"<w:r><w:t>Ref 4857 is </w:t></w:r>{_SIMPLE}")

    DocxToolkit(tmp_path).replace_docx_text("a.docx", "4857", "12", track_changes=False)

    assert _text(_content(path)) == "Ref 12 is 4857"


def _with_a_field_over_paragraphs(root: Path) -> Path:
    """A quote whose value starts in the first paragraph and ends in the third."""
    begun = _VALUE.replace("DOCPROPERTY Title", 'QUOTE "a"').removesuffix(_FIELD.format("end"))
    path = _write(root, begun)
    document = Document(str(path))
    for at, content in enumerate(
        (
            "<w:r><w:t>River Clerk</w:t></w:r>",
            f"<w:r><w:t>Depot 9</w:t></w:r>{_FIELD.format('end')}<w:r><w:t> Gate 29</w:t></w:r>",
        ),
        1,
    ):
        document.element.body.insert(at, parse_xml(f"<w:p {nsdecls('w')}>{content}</w:p>"))
    document.save(str(path))
    return path


@pytest.mark.parametrize("track_changes", [True, False])
@pytest.mark.parametrize("words", ["4857", "River Clerk", "Depot 9"])
def test_the_value_of_a_field_is_fixed_in_every_paragraph_it_spans(
    tmp_path: Path, words: str, track_changes: bool
) -> None:
    path = _with_a_field_over_paragraphs(tmp_path)
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)
    changes = [
        lambda: toolkit.replace_docx_text("a.docx", words, "x", track_changes=track_changes),
        lambda: toolkit.delete_docx_text("a.docx", words, track_changes=track_changes),
        lambda: toolkit.edit_docx_text("a.docx", [{"old_text": words, "new_text": "x"}]),
    ]
    if words != "Depot 9":  # The field ends right after that one.
        changes.append(
            lambda: toolkit.insert_docx_text("a.docx", "x", words, track_changes=track_changes)
        )

    for change in changes:
        with pytest.raises(ValueError, match="value of a field"):
            change()

    assert path.read_bytes() == original


@pytest.mark.parametrize("track_changes", [True, False])
def test_text_after_a_field_over_paragraphs_is_edited(tmp_path: Path, track_changes: bool) -> None:
    path = _with_a_field_over_paragraphs(tmp_path)
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text("a.docx", "Gate 29", "Gate 31", track_changes=track_changes)
    toolkit.insert_docx_text("a.docx", ",", "Depot 9", track_changes=track_changes)

    last = Document(str(path)).element.body[2]
    parts = [e.text or "end" for e in last.iter(qn("w:t"), qn("w:fldChar"))]
    assert parts[:2] == ["Depot 9", "end"]
    assert "".join(parts[2:]) == ", Gate 31"


def _with_a_text_box(root: Path, text: str) -> Path:
    return _write(
        root,
        "<w:r><w:t>Due 40, paid 15.</w:t></w:r><w:r><w:pict><v:shape "
        'xmlns:v="urn:schemas-microsoft-com:vml"><v:textbox><w:txbxContent>'
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p><w:p><w:r><w:t>Second</w:t></w:r></w:p>"
        "</w:txbxContent></v:textbox></v:shape></w:pict></w:r>",
    )


_BOTH: list[dict[str, Any]] = [{"old_text": "Due 40", "new_text": "Due 50", "replace_all": True}]
_EACH = [
    {"old_text": "Due 40, paid", "new_text": "Due 50, paid"},
    {"old_text": "Due 40 in", "new_text": "Due 50 in"},
]


@pytest.mark.parametrize("edits", [_BOTH, _EACH])
def test_a_paragraph_and_the_text_box_in_it_are_edited_together(
    tmp_path: Path, edits: list[dict[str, Any]]
) -> None:
    path = _with_a_text_box(tmp_path, "Due 40 in the box")

    DocxToolkit(tmp_path).edit_docx_text("a.docx", edits)

    paragraph = Document(str(path)).element.body[0]
    texts = [t.text for t in paragraph.iter(qn("w:t"))]
    assert texts == ["Due 50, paid 15.", "Due 50 in the box", "Second"]


@pytest.mark.parametrize("damaged", [0, 1, 2])
def test_damage_beside_two_edited_paragraphs_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damaged: int
) -> None:
    path = _with_a_text_box(tmp_path, "Due 40 in the box")
    original = path.read_bytes()
    save = DocxToolkit._save_edit

    def spoiled(self: DocxToolkit, edit: Any) -> dict[str, object]:
        list(edit.document.element.body[0].iter(qn("w:t")))[damaged].text += "!"
        return save(self, edit)

    monkeypatch.setattr(DocxToolkit, "_save_edit", spoiled)

    with pytest.raises(ValueError, match="Word save refused"):
        DocxToolkit(tmp_path).edit_docx_text("a.docx", _BOTH)

    assert path.read_bytes() == original


@pytest.mark.parametrize("operation", OPERATIONS)
def test_a_text_box_without_paragraph_ids_does_not_stop_an_edit(
    tmp_path: Path, operation: str
) -> None:
    path = _with_a_text_box(tmp_path, "In the box")
    new, edit = OPERATIONS[operation]

    edit(DocxToolkit(tmp_path))

    paragraph = Document(str(path)).element.body[0]
    texts = [t.text for t in paragraph.iter(qn("w:t"))]
    assert "In the box" in texts
    assert re.sub(r"[\n\t]", "", new) in "".join(texts)


_ELSEWHERE: dict[str, Edit] = {
    "insert": lambda t: t.insert_docx_text("a.docx", "0", "4857", track_changes=False),
    "delete": lambda t: t.delete_docx_text("a.docx", "4857", track_changes=False),
    "replace": lambda t: t.replace_docx_text("a.docx", "4857", "12", track_changes=False),
    "Edit": lambda t: t.edit_docx_text("a.docx", [{"old_text": "4857", "new_text": "12"}]),
    "Edit every one": lambda t: t.edit_docx_text(
        "a.docx", [{"old_text": "4857", "new_text": "12", "replace_all": True}]
    ),
}


def _with_a_fixed_neighbour(root: Path, fixed: str) -> Path:
    path = _write(root, "<w:r><w:t>Ref 4857 is open</w:t></w:r>")
    document = Document(str(path))
    document.element.body.insert(
        1, parse_xml(f"<w:p {nsdecls('w')}><w:r><w:t>Total </w:t></w:r>{fixed}</w:p>")
    )
    document.save(str(path))
    return path


@pytest.mark.parametrize("operation", _ELSEWHERE)
@pytest.mark.parametrize("fixed", [_SIMPLE, _VALUE, _CONTROL])
def test_the_same_text_in_another_paragraphs_field_does_not_count(
    tmp_path: Path, fixed: str, operation: str
) -> None:
    path = _with_a_fixed_neighbour(tmp_path, fixed)
    after = {"insert": "Ref 48570 is open", "delete": "Ref  is open"}

    _ELSEWHERE[operation](DocxToolkit(tmp_path))

    body = Document(str(path)).element.body
    assert _text(_content(path)) == after.get(operation, "Ref 12 is open")
    assert "4857" in "".join(t.text for t in body[1].iter(qn("w:t")))


@pytest.mark.parametrize("operation", _ELSEWHERE)
@pytest.mark.parametrize("instruction", ['QUOTE "4857"', "TOC"])
def test_the_same_text_in_a_field_over_paragraphs_does_not_count(
    tmp_path: Path, instruction: str, operation: str
) -> None:
    path = _with_a_field_over_paragraphs(tmp_path)
    document = Document(str(path))
    body = document.element.body
    next(body.iter(qn("w:instrText"))).text = instruction
    body[1].r_lst[0].text = "4857"
    body.insert(3, parse_xml(f"<w:p {nsdecls('w')}><w:r><w:t>Ref 4857 is open</w:t></w:r></w:p>"))
    document.save(str(path))
    after = {"insert": "Ref 48570 is open", "delete": "Ref  is open"}

    _ELSEWHERE[operation](DocxToolkit(tmp_path))

    texts = [p.text for p in Document(str(path)).paragraphs[:4]]
    assert texts == ["4857", "4857", "Depot 9 Gate 29", after.get(operation, "Ref 12 is open")]


@pytest.mark.parametrize("track_changes", [True, False])
def test_a_context_that_names_the_field_is_not_taken_for_other_text(
    tmp_path: Path, track_changes: bool
) -> None:
    path = _with_a_fixed_neighbour(tmp_path, _SIMPLE)
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)

    with pytest.raises(ValueError, match="different paragraphs"):
        toolkit.delete_docx_text("a.docx", "4857", "Total ", track_changes=track_changes)
    with pytest.raises(ValueError, match="value of a field"):
        toolkit.replace_docx_text("a.docx", "4857", "1", "Total ", track_changes=track_changes)

    assert path.read_bytes() == original


def test_an_insertion_parts_another_pending_one_and_either_can_be_settled(tmp_path: Path) -> None:
    """Bug 351."""
    path = _write(
        tmp_path, _PENDING.format("<w:r><w:t>Release cap: 15 USD; reserve cap: 20 USD.</w:t></w:r>")
    )
    toolkit = DocxToolkit(tmp_path)
    toolkit.insert_docx_text("a.docx", "0", "Release cap: 15", " USD")
    both = path.read_bytes()

    toolkit.edit_docx_review("a.docx", [{"op": "accept", "change": "71"}])
    toolkit.reject_docx_tracked_changes("a.docx")
    assert _text(_content(path)) == "Release cap: 15 USD; reserve cap: 20 USD."

    path.write_bytes(both)
    toolkit.edit_docx_review("a.docx", [{"op": "comment", "on": "reserve cap", "text": "why?"}])
    toolkit.reject_docx_tracked_changes("a.docx", author="Finance")
    assert _text(_content(path)) == "0"


def test_a_line_break_or_tab_that_is_asked_for_replaces_a_space(tmp_path: Path) -> None:
    path = _write(tmp_path, "<w:r><w:t>12 Quay Road, Porto</w:t></w:r>")
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text("a.docx", "Road, Porto", "Road,\nPorto", track_changes=False)
    toolkit.edit_docx_text("a.docx", [{"old_text": "12 Quay", "new_text": "12\tQuay"}])

    assert _text(_content(path)) == "12\tQuay Road,\nPorto"


def test_quotes_the_request_does_not_change_stay_as_they_are(tmp_path: Path) -> None:
    path = _write(tmp_path, "<w:r><w:t>It’s due “today”</w:t></w:r>")

    DocxToolkit(tmp_path).replace_docx_text(
        "a.docx", 'It\'s due "today"', 'It\'s paid "today"', track_changes=False
    )

    assert _text(_content(path)) == "It’s paid “today”"


@pytest.mark.parametrize("track_changes", [True, False])
@pytest.mark.parametrize(
    ("text", "find", "replace", "expected"),
    [
        ("Due: “Monday” 9", 'DUE: "Monday" 9', 'DUE: "Monday" 8', "DUE: “Monday” 8"),
        ("due date", "DUE DATE", "DUE DATE 4", "DUE DATE 4"),
        ("“Due” date", '"due" date', '"due" day', '"due" day'),
        ("Road, Porto", "Road, Porto", "Road,\rPorto", "Road,\nPorto"),
    ],
)
def test_a_search_that_ignores_case_writes_the_new_text_as_given(
    tmp_path: Path, text: str, find: str, replace: str, expected: str, track_changes: bool
) -> None:
    path = _write(tmp_path, f"<w:r><w:t>{text}</w:t></w:r>")
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text(
        "a.docx", find, replace, ignore_case=True, track_changes=track_changes
    )
    toolkit.accept_docx_tracked_changes("a.docx")

    assert _text(_content(path)) == expected


def test_a_native_hyphen_stays_when_the_number_beside_it_changes(tmp_path: Path) -> None:
    path = _write(tmp_path, "<w:r><w:t>INV</w:t><w:noBreakHyphen/><w:t>15 is due</w:t></w:r>")

    DocxToolkit(tmp_path).replace_docx_text("a.docx", "INV-15", "INV-16", track_changes=False)

    paragraph = Document(str(path)).element.body[0]
    assert [t.text for t in paragraph.iter(qn("w:t"))] == ["INV", "16 is due"]
    assert len(list(paragraph.iter(qn("w:noBreakHyphen")))) == 1


@pytest.mark.parametrize("track_changes", [True, False])
def test_a_word_put_in_before_a_link_is_not_part_of_the_link(
    tmp_path: Path, track_changes: bool
) -> None:
    text = '<w:t xml:space="preserve"> the terms</w:t>'
    link = f'<w:hyperlink w:anchor="terms"><w:r>{text}</w:r></w:hyperlink>'
    path = _write(tmp_path, f"<w:r><w:t>See</w:t></w:r>{link}")

    DocxToolkit(tmp_path).replace_docx_text(
        "a.docx", "See the terms", "See all the terms", track_changes=track_changes
    )

    paragraph = Document(str(path)).element.body[0]
    assert "".join(t.text for t in paragraph.iter(qn("w:t"))) == "See all the terms"
    (inside,) = paragraph.iter(qn("w:hyperlink"))
    assert "".join(t.text for t in inside.iter(qn("w:t"))) == " the terms"


@pytest.mark.parametrize(
    ("content", "deleted", "inserted"),
    [
        ("<w:r><w:t>Due in 40 days</w:t></w:r>", ["Due in 40 days"], ["Pay in 40 weeks"]),
        (
            f"<w:r><w:t>Due </w:t></w:r><w:r>{_BOLD}<w:t>in 40</w:t></w:r>"
            "<w:r><w:t> days</w:t></w:r>",
            ["Due", "days"],
            ["Pay", "weeks"],
        ),
        (
            "<w:r><w:t>Due in</w:t><w:pict/><w:t> 40 days</w:t></w:r>",
            ["Due", "days"],
            ["Pay", "weeks"],
        ),
    ],
)
def test_changed_words_are_one_revision_when_nothing_else_stands_between(
    tmp_path: Path, content: str, deleted: list[str], inserted: list[str]
) -> None:
    path = _write(tmp_path, content)
    toolkit = DocxToolkit(tmp_path)

    toolkit.replace_docx_text("a.docx", "Due in 40 days", "Pay in 40 weeks")

    paragraph = Document(str(path)).element.body[0]
    for name, kind, texts in (("w:del", "w:delText", deleted), ("w:ins", "w:t", inserted)):
        found = ["".join(t.text for t in e.iter(qn(kind))) for e in paragraph.iter(qn(name))]
        assert found == texts


def test_text_put_in_before_a_word_of_a_pending_insertion_stands_before_it(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _PENDING.format("<w:r><w:t>Cap 15; </w:t></w:r><w:r><w:t>reserve 20</w:t></w:r>"),
    )

    DocxToolkit(tmp_path).replace_docx_text("a.docx", "reserve 20", "new reserve 20")

    assert _text(_content(path)) == "Cap 15; new reserve 20"


def test_new_text_does_not_take_over_a_pending_formatting_change(tmp_path: Path) -> None:
    pending = '<w:rPrChange w:id="5" w:author="Finance"><w:rPr/></w:rPrChange>'
    path = _write(tmp_path, f"<w:r><w:rPr><w:b/>{pending}</w:rPr><w:t>Due 40, paid 15.</w:t></w:r>")

    DocxToolkit(tmp_path).replace_docx_text("a.docx", "40", "50")

    (added,) = Document(str(path)).element.body[0].iter(qn("w:ins"))
    assert list(added.iter(qn("w:b")))
    assert not list(added.iter(qn("w:rPrChange")))


def test_a_refusal_quotes_only_the_text_of_the_first_fixed_part(tmp_path: Path) -> None:
    _write(tmp_path, _CONTROL + _SIMPLE.replace("4857", "99"))

    with pytest.raises(ValueError, match="'4857' is in a content control"):
        DocxToolkit(tmp_path).delete_docx_text("a.docx", "485799")


def _drop(name: str) -> Callable[[Any], None]:
    def damage(paragraph: Any) -> None:
        element = next(paragraph.iter(qn(name)))
        element.getparent().remove(element)

    return damage


def _retext(old: str, new: str) -> Callable[[Any], None]:
    def damage(paragraph: Any) -> None:
        text = next(t for t in paragraph.iter(qn("w:t"), qn("w:delText")) if old in t.text)
        text.text = text.text.replace(old, new)

    return damage


def _drop_bookmark(paragraph: Any) -> None:
    _drop("w:bookmarkStart")(paragraph)
    _drop("w:bookmarkEnd")(paragraph)


def _unbold(paragraph: Any) -> None:
    bold = next(paragraph.iter(qn("w:b")))
    bold.getparent().remove(bold)


def _move_tab(paragraph: Any) -> None:
    tab = next(paragraph.iter(qn("w:tab")))
    tab.getparent().addnext(parse_xml(f"<w:r {nsdecls('w')}><w:t/></w:r>"))
    tab.getparent().getnext().append(tab)


def _retarget(paragraph: Any) -> None:
    next(paragraph.iter(qn("w:hyperlink"))).set(qn("w:anchor"), "other")


_WHOLE = (
    f"<w:r>{_BOLD}<w:t>Due 40 </w:t><w:pict/><w:tab/><w:t>EUR</w:t><w:br/><w:t>net</w:t></w:r>"
    f'<w:bookmarkStart w:id="8" w:name="k"/><w:bookmarkEnd w:id="8"/>{_VALUE}'
    '<w:hyperlink w:anchor="terms"><w:r><w:t>terms</w:t></w:r></w:hyperlink>'
)
DAMAGE = {
    "tab lost": _drop("w:tab"),
    "break lost": _drop("w:br"),
    "picture lost": _drop("w:pict"),
    "field instruction lost": _drop("w:instrText"),
    "field mark lost": _drop("w:fldChar"),
    "bookmark lost": _drop_bookmark,
    "other text changed": _retext("terms", "term"),
    "text doubled": _retext("net", "netnet"),
    "formatting lost": _unbold,
    "tab moved": _move_tab,
    "link target changed": _retarget,
}
_DAMAGED = {
    name: OPERATIONS[name]
    for name in ("insert tracked", "insert direct", "delete tracked", "replace direct", "Edit")
}


@pytest.mark.parametrize("operation", _DAMAGED)
@pytest.mark.parametrize("damage", DAMAGE)
def test_damage_inside_the_named_paragraph_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str, operation: str
) -> None:
    path = _write(tmp_path, _WHOLE)
    original = path.read_bytes()
    save = DocxToolkit._save_edit

    def damaged(self: DocxToolkit, edit: Any) -> dict[str, object]:
        DAMAGE[damage](edit.document.element.body[0])
        return save(self, edit)

    monkeypatch.setattr(DocxToolkit, "_save_edit", damaged)

    with pytest.raises(ValueError, match="Word save refused in paragraph 1"):
        OPERATIONS[operation][1](DocxToolkit(tmp_path))

    assert path.read_bytes() == original


def test_a_tracked_deletion_that_loses_its_text_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _WHOLE)
    original = path.read_bytes()
    save = DocxToolkit._save_edit

    def damaged(self: DocxToolkit, edit: Any) -> dict[str, object]:
        _retext("40", "4")(edit.document.element.body[0])
        return save(self, edit)

    monkeypatch.setattr(DocxToolkit, "_save_edit", damaged)

    with pytest.raises(ValueError, match="does not bring the original back"):
        DocxToolkit(tmp_path).delete_docx_text("a.docx", "40")

    assert path.read_bytes() == original


def _two_tables(root: Path, cells: tuple[str, str]) -> Path:
    document = Document()
    for texts in (cells, ("Invoice", "1050")):
        table = document.add_table(rows=1, cols=2)
        for cell, text in zip(table.rows[0].cells, texts, strict=True):
            cell.text = text
        document.add_paragraph()
    path = root / "a.docx"
    document.save(str(path))
    return path


def test_tables_are_joined_by_the_text_of_one_cell(tmp_path: Path) -> None:
    """Bug 326."""
    path = _two_tables(tmp_path, ("North", "East"))
    original = path.read_bytes()
    toolkit = DocxToolkit(tmp_path)

    with pytest.raises(ValueError, match="no table holds"):
        toolkit.edit_docx_structure("a.docx", [{"op": "join_tables", "table": "NorthEast"}])
    assert path.read_bytes() == original

    toolkit.edit_docx_structure("a.docx", [{"op": "join_tables", "table": "North"}])
    assert len(Document(str(path)).tables) == 1
