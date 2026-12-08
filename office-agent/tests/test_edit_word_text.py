"""Edit and MultiEdit change a Word document's text in place, keeping its formatting."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from coscribe.tools import build_file_tools
from coscribe.tools._native_docx_tracks.tracks import _widen_insertion
from coscribe.tools.office.docx import DocxToolkit, build_docx_tools
from coscribe.tools.office.docx._edit_text import without_markdown


def _tools(root: Path) -> dict[str, Callable[..., Any]]:
    office = build_docx_tools(DocxToolkit(root))
    return {tool.__name__: tool for tool in build_file_tools(root, office_tools=office)}


def _report(root: Path) -> Path:
    from docx import Document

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
    from docx import Document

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
    from docx import Document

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
    from docx import Document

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
    from docx import Document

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


@pytest.mark.parametrize(
    ("parts", "widened"),
    [
        (("in the ", "", "far ", "north"), ("in the ", "north", "far north", "")),
        (("the north", "", " today", ""), ("the ", "north", "north today", "")),
        (("a ", "b", "c", " d"), ("a ", "b", "c", " d")),
    ],
)
def test_a_pure_insertion_takes_a_neighbouring_word(
    parts: tuple[str, str, str, str], widened: tuple[str, str, str, str]
) -> None:
    assert _widen_insertion(*parts) == widened


def test_a_plain_match_has_no_note_and_literal_marks_are_text(tmp_path: Path) -> None:
    from docx import Document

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
    from docx import Document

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

    from docx import Document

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
