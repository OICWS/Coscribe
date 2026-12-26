import io
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.shared import RGBColor
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

from coscribe.runtime import get_tool_metadata
from coscribe.tools.office.document_tools import DocumentToolkit, build_document_tools
from coscribe.tools.office.markdown_blocks import parse_inline_runs
from tests.libreoffice_probe import convert_with_libreoffice

from .libreoffice_probe import libreoffice_works


def _tools_by_name(root: Path) -> dict[str, object]:
    return {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]


def _libreoffice_actually_works() -> bool:
    return libreoffice_works()


DOCUMENT_CONTENT = """\
# Report

Some intro paragraph.

## Findings

- first point
- second point

| name | score |
| --- | --- |
| Alice | 9 |
| Bob | 7 |
"""


def test_write_docx_then_read_docx_round_trips_structure(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="report.docx", content=DOCUMENT_CONTENT)

    text = tools["ReadDocument"](path="report.docx")

    assert "# Report" in text
    assert "## Findings" in text
    assert "Some intro paragraph." in text
    assert "- first point" in text
    assert "- second point" in text
    assert "| Alice | 9 |" in text
    assert "| Bob | 7 |" in text
    assert text.rsplit("\n\n", 1)[1].startswith("When you change this document, change only what")


def test_parse_inline_runs_leaves_file_names_and_identifiers_alone() -> None:
    """Real bug: a report naming sales_2025.csv and sales_report.xlsx lost
    both underscores (the text between them became italic)."""
    for text in (
        "sales_2025.csv and sales_report.xlsx",
        "snake_case_name",
        "2*3*4 = 24",
        "the file *.txt and *.csv",
    ):
        assert parse_inline_runs(text) == [(text, False, False)]


def test_parse_inline_runs_still_formats_where_markdown_does_and_honours_escapes() -> None:
    assert parse_inline_runs("a **b** and _c_ and *d*.") == [
        ("a ", False, False),
        ("b", True, False),
        (" and ", False, False),
        ("c", False, True),
        (" and ", False, False),
        ("d", False, True),
        (".", False, False),
    ]
    assert parse_inline_runs("\\_not italic\\_ and \\*star\\*") == [
        ("_not italic_ and *star*", False, False)
    ]


def test_parse_inline_runs_splits_bold_and_italic_markers() -> None:
    assert parse_inline_runs("plain text") == [("plain text", False, False)]
    assert parse_inline_runs("**bold**") == [("bold", True, False)]
    assert parse_inline_runs("*italic*") == [("italic", False, True)]
    assert parse_inline_runs("_also italic_") == [("also italic", False, True)]
    assert parse_inline_runs("a **b** c *d* e") == [
        ("a ", False, False),
        ("b", True, False),
        (" c ", False, False),
        ("d", False, True),
        (" e", False, False),
    ]
    assert parse_inline_runs("***both***") == [("both", True, True)]


def test_a_long_run_of_open_markers_is_plain_text() -> None:
    text = "[" * 5000 + "** " * 3000

    assert parse_inline_runs(text) == [(text, False, False)]


def test_parse_inline_runs_leaves_an_unterminated_marker_as_plain_text() -> None:
    # A lone asterisk with no closing partner (e.g. "the file *.txt") isn't
    # markup -- it should pass through unchanged, not swallow the rest of
    # the string as unterminated italics.
    assert parse_inline_runs("the file *.txt is here") == [("the file *.txt is here", False, False)]


def test_write_docx_bold_and_italic_markers_become_real_formatting(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="formatted.docx",
        content="This is **bold** and *italic* and plain text.",
    )

    document = Document(tmp_path / "formatted.docx")
    paragraph = document.paragraphs[0]
    run_texts = [run.text for run in paragraph.runs]

    assert "".join(run_texts) == "This is bold and italic and plain text."
    assert not any("*" in text for text in run_texts)
    bold_runs = [run for run in paragraph.runs if run.bold]
    italic_runs = [run for run in paragraph.runs if run.italic]
    assert [run.text for run in bold_runs] == ["bold"]
    assert [run.text for run in italic_runs] == ["italic"]

    # And it round-trips back through ReadDocument as real markdown, not
    # literal asterisks.
    text = tools["ReadDocument"](path="formatted.docx")
    assert "**bold**" in text


def test_read_docx_surfaces_run_level_formatting_not_just_paragraph_text(
    tmp_path: Path,
) -> None:
    # A doc built directly with python-docx (not through WriteDocument) with
    # run-level bold and a "List Number" style paragraph -- content a naive
    # paragraph.text walk would flatten away but mammoth/markdownify (what
    # ReadDocument is built on) should surface as real markdown.
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("plain ")
    paragraph.add_run("bold").bold = True
    document.add_paragraph("first", style="List Number")
    document.add_paragraph("second", style="List Number")
    document.save(tmp_path / "formatted.docx")

    text = DocumentToolkit(tmp_path).read_docx("formatted.docx")

    assert "**bold**" in text
    assert "1. first" in text
    assert "2. second" in text


def test_read_docx_names_a_picture_instead_of_inlining_its_bytes(tmp_path: Path) -> None:
    import io

    from PIL import Image

    picture = io.BytesIO()
    Image.new("RGB", (400, 400), "red").save(picture, format="PNG")
    picture.seek(0)
    document = Document()
    document.add_paragraph("Before the picture.")
    document.add_picture(picture)
    picture.seek(0)
    described = document.add_picture(picture)
    described._inline.docPr.set("descr", "Sales by region")
    document.save(tmp_path / "picture.docx")

    text = DocumentToolkit(tmp_path).read_docx("picture.docx")

    assert "![picture (image/png)]()" in text
    assert "![Sales by region]()" in text  # a description the document gives is kept
    shown, hint = text.split("\n\nBefore cropping")
    assert "base64" not in shown and len(shown) < 200
    assert '"Word Documents" skill' in hint


def test_read_docx_names_what_markdown_cannot_show(tmp_path: Path) -> None:
    from docx.oxml import parse_xml

    document = Document()
    document.add_paragraph("Plain words.")
    math = (
        '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        "<m:oMathPara><m:oMath><m:r><m:t>y=</m:t></m:r></m:oMath></m:oMathPara></w:p>"
    )
    document.element.body.insert(0, parse_xml(math))
    document.save(tmp_path / "math.docx")
    Document().save(tmp_path / "plain.docx")

    text = DocumentToolkit(tmp_path).read_docx("math.docx")

    assert 'Not in the text above: 1 equation ("y=")' in text
    assert '"Word Documents" skill' in text
    assert "Not in the text above" not in DocumentToolkit(tmp_path).read_docx("plain.docx")


def test_write_pdf_then_read_pdf_recovers_text_content(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePdf"](path="report.pdf", content=DOCUMENT_CONTENT)

    text = tools["ReadPdf"](path="report.pdf")

    assert "Report" in text
    assert "Findings" in text
    assert "first point" in text
    assert "second point" in text
    assert "Alice" in text
    # A PDF the person asks to change goes back as a PDF, not only as the Word file it was
    # rebuilt in.
    assert "export that to PDF and give them the PDF." in text
    assert "Bob" in text


def test_write_docx_does_not_overwrite_when_disabled(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="a.docx", content="# Original")

    with pytest.raises(FileExistsError):
        tools["WriteDocument"](path="a.docx", content="# Replacement", overwrite=False)

    assert "Original" in tools["ReadDocument"](path="a.docx")


def test_write_pdf_does_not_overwrite_when_disabled(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePdf"](path="a.pdf", content="Original")

    with pytest.raises(FileExistsError):
        tools["WritePdf"](path="a.pdf", content="Replacement", overwrite=False)

    assert "Original" in tools["ReadPdf"](path="a.pdf")


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def test_write_docx_gives_a_new_document_the_house_style(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="r.docx",
        content="# 半年总结\n\n正文。\n\n| 区域 | 收入 |\n| --- | --- |\n| 华东 | 100 |\n"
        "| 华南 | 80 |\n| 合计 | 180 |",
    )

    document = Document(str(tmp_path / "r.docx"))
    fonts = document.styles.element.find(f"{_W}docDefaults").find(f".//{_W}rFonts")
    assert fonts.get(f"{_W}eastAsia") == "微软雅黑"
    assert fonts.get(f"{_W}eastAsiaTheme") is None
    assert fonts.get(f"{_W}hint") == "eastAsia"
    assert document.styles["Heading 1"].font.color.rgb == RGBColor.from_string("1F4E79")
    assert round(document.sections[0].page_width.mm) == 210

    table = document.tables[0]
    assert table.style.style_id == "ReportTable"
    look = table._tbl.tblPr.find(f"{_W}tblLook")  # noqa: SLF001
    assert (look.get(f"{_W}firstRow"), look.get(f"{_W}lastRow")) == ("1", "1")

    footer = document.sections[0].footer._element  # noqa: SLF001
    assert any(" PAGE " == (node.text or "") for node in footer.iter(f"{_W}instrText"))


def _language(path: Path) -> tuple[str | None, str | None, str | None]:
    document = Document(str(path))
    defaults = document.styles.element.find(f"{_W}docDefaults")
    lang = defaults.find(f".//{_W}lang")
    face = defaults.find(f".//{_W}rFonts").get(f"{_W}eastAsia")
    return lang.get(f"{_W}val"), lang.get(f"{_W}eastAsia"), face


@pytest.mark.parametrize(
    ("language", "content", "expected"),
    [
        ("", "# 报告\n\n正文。", ("en-US", "zh-CN", "微软雅黑")),
        ("", "# 報告\n\nこれはテストです。", ("en-US", "ja-JP", "游ゴシック")),
        ("", "# 보고서\n\n본문입니다.", ("en-US", "ko-KR", "맑은 고딕")),
        ("zh-Hant", "# 報告\n\n正文。", ("en-US", "zh-TW", "微軟正黑體")),
        ("zh-Hant-TW", "# 報告\n\n正文。", ("en-US", "zh-TW", "微軟正黑體")),
        ("zh-Hant-CN", "# 報告\n\n正文。", ("en-US", "zh-TW", "微軟正黑體")),
        ("zh-Hans-CN", "# 报告\n\n正文。", ("en-US", "zh-CN", "微软雅黑")),
        ("cmn-Hans-CN", "# 报告\n\n正文。", ("en-US", "zh-CN", "微软雅黑")),
        ("ja-Jpan-JP", "# 報告\n\n本文。", ("en-US", "ja-JP", "游ゴシック")),
        ("en-gb", "# Report\n\nPlain text.", ("en-GB", None, "微软雅黑")),
    ],
)
def test_write_docx_marks_the_document_in_its_language(
    tmp_path: Path, language: str, content: str, expected: tuple[str, str | None, str]
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="d.docx", content=content, language=language)

    val, east_asian, face = _language(tmp_path / "d.docx")
    assert (val, east_asian if expected[1] else None, face) == expected


def test_write_docx_refuses_a_language_that_is_not_a_tag(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    with pytest.raises(ValueError, match="language tag"):
        tools["WriteDocument"](path="d.docx", content="x", language="Chinese please")
    assert not (tmp_path / "d.docx").exists()


def test_write_docx_restarts_each_numbered_list_and_titles_the_first_heading(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="n.docx",
        content="# Report\n\n## Problems\n\n1. a\n2. b\n\n## Plans\n\n1. c\n2. d\n\n[TOC]",
    )

    document = Document(str(tmp_path / "n.docx"))
    assert document.paragraphs[0].style.name == "Title"
    items = [p for p in document.paragraphs if p.style.name == "List Number"]
    num_ids = [p._p.pPr.numPr.numId.val for p in items]  # noqa: SLF001
    assert num_ids[0] == num_ids[1] != num_ids[2] == num_ids[3]
    numbering = document.part.numbering_part.element
    for num_id in {num_ids[0], num_ids[2]}:
        override = numbering.num_having_numId(num_id).find(f"{_W}lvlOverride/{_W}startOverride")
        assert override.get(f"{_W}val") == "1"
    toc_entries = [p.text for p in document.paragraphs if p.style.name.lower().startswith("toc")]
    assert "Report" not in toc_entries and "Plans" in toc_entries


def test_write_docx_marks_no_total_row_when_the_last_row_is_data(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="t.docx", content="| Region | Revenue |\n| --- | --- |\n| North | 1 |\n| South | 2 |"
    )

    look = Document(str(tmp_path / "t.docx")).tables[0]._tbl.tblPr.find(f"{_W}tblLook")  # noqa: SLF001
    assert look.get(f"{_W}lastRow") == "0"


def test_write_docx_leaves_a_templates_styles_alone(tmp_path: Path) -> None:
    Document().save(str(tmp_path / "template.docx"))
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="new.docx",
        content="# Title\n\n| a | b |\n| --- | --- |\n| 1 | 2 |",
        template_path="template.docx",
    )

    document = Document(str(tmp_path / "new.docx"))
    assert document.tables[0].style.name == "Table Grid"
    assert document.styles["Heading 1"].font.color.rgb != RGBColor.from_string("1F4E79")
    assert round(document.sections[0].page_width.mm) == 216
    assert not document.sections[0].footer.paragraphs[0].text


def test_write_docx_with_template_path_keeps_page_setup_and_drops_old_content(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="template.docx", content="# Old Title\n- old bullet")

    template = Document(tmp_path / "template.docx")
    template.sections[0].page_width = 5486400  # A5 width, in EMU
    template.save(tmp_path / "template.docx")

    tools["WriteDocument"](
        path="new.docx", content="# New Title\n- new bullet", template_path="template.docx"
    )

    text = tools["ReadDocument"](path="new.docx")
    assert "New Title" in text
    assert "new bullet" in text
    assert "Old Title" not in text
    assert "old bullet" not in text

    new_doc = Document(tmp_path / "new.docx")
    assert new_doc.sections[0].page_width == 5486400


def test_write_docx_with_missing_template_path_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(ValueError, match="does not exist"):
        tools["WriteDocument"](path="new.docx", content="# Hi", template_path="missing.docx")


def test_write_docx_toc_marker_inserts_a_toc_field_and_no_update_prompt(
    tmp_path: Path,
) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    result = tools["WriteDocument"](
        path="report.docx", content="# Title\n\n[TOC]\n\n## Section\n\nBody text."
    )
    assert result["has_toc"] is True

    doc = Document(tmp_path / "report.docx")
    instr_texts = [el.text for el in doc.element.body.iter(qn("w:instrText")) if el.text]
    assert any("TOC" in text for text in instr_texts)

    # updateFields would make Word ask whether to update fields that may refer to other files.
    assert doc.settings.element.find(qn("w:updateFields")) is None


def test_a_pagebreak_line_starts_the_next_block_on_a_new_page(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="cover.docx", content="# Title\n\nCover text.\n\n[PAGEBREAK]\n\n## Next\n\nBody."
    )

    paragraphs = {p.text: p for p in Document(tmp_path / "cover.docx").paragraphs}
    assert paragraphs["Next"]._p.find(f"{qn('w:pPr')}/{qn('w:pageBreakBefore')}") is not None
    assert paragraphs["Cover text."]._p.find(f"{qn('w:pPr')}/{qn('w:pageBreakBefore')}") is None
    assert "[PAGEBREAK]" not in paragraphs


def test_a_pagebreak_before_a_table_gets_a_paragraph_to_start_the_page(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="t.docx", content="Intro.\n\n[PAGEBREAK]\n\n| a | b |\n| --- | --- |\n| 1 | 2 |"
    )

    document = Document(tmp_path / "t.docx")
    starter = document.paragraphs[-1]
    assert (
        starter.text == ""
        and starter._p.find(f"{qn('w:pPr')}/{qn('w:pageBreakBefore')}") is not None
    )
    assert len(document.tables) == 1


def test_a_pagebreak_in_a_pdf_starts_a_new_page(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePdf"](path="two.pdf", content="First page.\n\n[PAGEBREAK]\n\nSecond page.")

    second = tools["ReadPdf"](path="two.pdf", start_page=2, end_page=2)
    assert "Second page." in second and "First page." not in second


# The opening line keeps "# Handbook" a heading rather than the document's title.
TOC_CONTENT = (
    "Internal.\n\n# Handbook\n\n[TOC]\n\n## Setup\n\nInstall it.\n\n"
    "### Windows\n\nRun the installer.\n\n## Usage\n\nRun it."
)


def _toc_field_result(doc: Document) -> list[tuple[str, str]]:
    """(paragraph style id, text) of each paragraph between the TOC field's
    separate and end marks."""
    from docx.oxml.ns import qn

    result: list[tuple[str, str]] = []
    inside = False
    for paragraph in doc.paragraphs:
        text = ""
        for element in paragraph._p.iter(qn("w:fldChar"), qn("w:t")):
            if element.tag == qn("w:t"):
                text += element.text if inside else ""
            elif element.get(qn("w:fldCharType")) == "separate":
                inside = True
            elif element.get(qn("w:fldCharType")) == "end" and inside:
                result.append((paragraph.style.style_id, text))
                return result
        if inside:
            result.append((paragraph.style.style_id, text))
    raise AssertionError("no TOC field result found")


def test_write_docx_toc_result_lists_the_headings_written_after_it(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="report.docx", content=TOC_CONTENT)

    result = _toc_field_result(Document(tmp_path / "report.docx"))

    assert result == [
        ("TOC1", "Handbook"),
        ("TOC2", "Setup"),
        ("TOC3", "Windows"),
        ("TOC2", "Usage"),
    ]


def test_write_docx_contents_title_stays_out_of_its_own_list(tmp_path: Path) -> None:
    """A new document has no "TOC Heading" style, so "# Contents" above [TOC] was a Heading 1
    and the list opened with its own title."""
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="report.docx", content="# Report\n\n# Contents\n\n[TOC]\n\n## Setup\n\nText."
    )

    document = Document(tmp_path / "report.docx")

    assert _toc_field_result(document) == [("TOC2", "Setup")]
    assert [p.style.name for p in document.paragraphs if p.text == "Contents"] == ["TOC Heading"]


@pytest.mark.parametrize(
    ("levels", "expected"),
    [('"1-3"', ["One", "Two", "Three"]), ('"2-4"', ["Two", "Three", "Four"])],
)
def test_toc_result_keeps_only_the_heading_levels_its_field_asks_for(
    levels: str, expected: list[str]
) -> None:
    from docx.oxml.ns import qn

    from coscribe.tools.office.docx._xml import _add_toc, _fill_toc

    doc = Document()
    toc = _add_toc(doc)
    instr = next(toc._p.iter(qn("w:instrText")))
    instr.text = instr.text.replace('"1-3"', levels)
    _fill_toc(doc, toc, [(1, "One"), (2, "Two"), (3, "Three"), (4, "Four")])

    assert [text for _, text in _toc_field_result(doc)] == expected


def test_write_docx_toc_with_no_headings_says_so_like_word(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="report.docx", content="[TOC]\n\nJust text.")

    result = _toc_field_result(Document(tmp_path / "report.docx"))

    assert [text for _, text in result] == ["No table of contents entries found."]


def test_write_docx_tracked_toc_marks_every_entry_inserted(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="report.docx", content=TOC_CONTENT, track_changes=True)

    doc = Document(tmp_path / "report.docx")
    toc_paragraphs = [p for p in doc.paragraphs if p.style.style_id.startswith("TOC")]
    assert len(toc_paragraphs) == 4
    for paragraph in toc_paragraphs:
        assert paragraph._p.findall(qn("w:r")) == []


@pytest.mark.parametrize("tool", ["ReplaceDocumentText", "DeleteDocumentText"])
def test_editing_a_heading_ignores_its_copy_in_the_toc(tmp_path: Path, tool: str) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="report.docx", content=TOC_CONTENT)
    if tool == "ReplaceDocumentText":
        tools[tool](path="report.docx", find="Windows", replace="Linux")
    else:
        tools[tool](path="report.docx", text="Windows")

    doc = Document(tmp_path / "report.docx")
    heading = next(p for p in doc.paragraphs if p.style.name == "Heading 3")
    assert heading._p.findall(f".//{qn('w:del')}") != []
    assert [text for _, text in _toc_field_result(doc)][2] == "Windows"


def test_add_docx_image_after_a_heading_ignores_its_copy_in_the_toc(tmp_path: Path) -> None:
    from PIL import Image

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="report.docx", content=TOC_CONTENT)
    Image.new("RGB", (40, 20), "red").save(tmp_path / "pic.png")

    tools["AddDocumentImage"](path="report.docx", image_path="pic.png", after_text="Usage")

    texts = _body_texts(tmp_path / "report.docx")
    assert texts[-3:] == ["Usage", "[picture]", "Run it."]


def test_toc_style_keeps_a_template_style_that_already_has_the_id_toc1(tmp_path: Path) -> None:
    from docx.enum.style import WD_STYLE_TYPE

    template = Document()
    template.styles.add_style("Box Contents", WD_STYLE_TYPE.PARAGRAPH).style_id = "TOC1"
    template.save(str(tmp_path / "template.docx"))
    tools = _tools_by_name(tmp_path)

    tools["WriteDocument"](path="report.docx", content=TOC_CONTENT, template_path="template.docx")

    doc = Document(tmp_path / "report.docx")
    ids = [style.style_id for style in doc.styles]
    assert len(ids) == len(set(ids))
    assert doc.styles.get_by_id("TOC1", WD_STYLE_TYPE.PARAGRAPH).name == "Box Contents"
    entry = next(p for p in doc.paragraphs if p.text == "Handbook" and "toc" in p.style.name)
    assert entry.style.name == "toc 1"


def test_toc_style_reuses_a_template_toc1_style_found_by_its_id(tmp_path: Path) -> None:
    from docx.enum.style import WD_STYLE_TYPE

    template = Document()
    template.styles.add_style("TOC1", WD_STYLE_TYPE.PARAGRAPH).style_id = "TOC1"
    template.save(str(tmp_path / "template.docx"))
    tools = _tools_by_name(tmp_path)

    tools["WriteDocument"](path="report.docx", content=TOC_CONTENT, template_path="template.docx")

    doc = Document(tmp_path / "report.docx")
    assert [s.name for s in doc.styles if s.name.lower().replace(" ", "") == "toc1"] == ["TOC1"]
    assert _toc_field_result(doc)[0] == ("TOC1", "Handbook")


@pytest.mark.real_libreoffice
@pytest.mark.skipif(not _libreoffice_actually_works(), reason="LibreOffice not usable here")
def test_write_docx_toc_renders_as_a_contents_list_in_libreoffice(tmp_path: Path) -> None:
    from coscribe.tools.convert import build_convert_tools

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="report.docx", content=TOC_CONTENT)
    convert, _check, _compare = build_convert_tools(tmp_path, state_dir=tmp_path / "state")
    convert(path="report.docx", to_format="pdf", output_path="report.pdf")

    text = tools["ReadPdf"](path="report.pdf")

    contents = text[text.index("Handbook") : text.index("Install it.")]
    # The contents list, then the "Setup" heading itself, come before its body.
    assert contents.split() == ["Handbook", "Handbook", "Setup", "Windows", "Usage", "Setup"]
    assert "Update Field" not in text


def test_write_docx_without_toc_marker_reports_no_toc(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    result = tools["WriteDocument"](path="report.docx", content="# Title\n\nBody.")
    assert result["has_toc"] is False


def test_write_docx_comment_marker_creates_a_word_comment_and_strips_the_marker(
    tmp_path: Path,
) -> None:
    import zipfile

    from lxml import etree

    tools = _tools_by_name(tmp_path)
    result = tools["WriteDocument"](
        path="report.docx",
        content="# Title\n\nSome text here. {{comment: please verify this}}\n",
        comment_author="Reviewer Bot",
    )
    assert result["comments_added"] == 1

    text = tools["ReadDocument"](path="report.docx")
    assert "{{comment:" not in text
    assert "Some text here." in text

    with zipfile.ZipFile(tmp_path / "report.docx") as archive:
        comments_xml = archive.read("word/comments.xml")
        content_types = archive.read("[Content_Types].xml")
        rels = archive.read("word/_rels/document.xml.rels")

    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    comments_root = etree.fromstring(comments_xml)
    comments = comments_root.findall(f"{{{w_ns}}}comment")
    assert len(comments) == 1
    assert comments[0].get(f"{{{w_ns}}}author") == "Reviewer Bot"
    comment_text = comments[0].find(f".//{{{w_ns}}}t")
    assert comment_text is not None
    assert comment_text.text == "please verify this"

    assert b"/word/comments.xml" in content_types
    assert b"relationships/comments" in rels


def test_write_docx_without_comment_marker_reports_zero_comments(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    result = tools["WriteDocument"](path="report.docx", content="# Title\n\nPlain text.")
    assert result["comments_added"] == 0


def test_write_docx_page_size_and_orientation_are_applied(tmp_path: Path) -> None:
    from docx.enum.section import WD_ORIENT

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="report.docx", content="# Title", page_size="a4", orientation="landscape"
    )

    doc = Document(tmp_path / "report.docx")
    section = doc.sections[0]
    assert section.orientation == WD_ORIENT.LANDSCAPE
    assert section.page_width > section.page_height  # wider than tall once landscape


def test_write_docx_rejects_unknown_page_size(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    with pytest.raises(ValueError, match="Unknown page_size"):
        tools["WriteDocument"](path="report.docx", content="# Title", page_size="tabloid")


def test_write_docx_rejects_unknown_orientation(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    with pytest.raises(ValueError, match="Unknown orientation"):
        tools["WriteDocument"](path="report.docx", content="# Title", orientation="sideways")


def test_write_docx_track_changes_wraps_new_content_in_tracked_insertions(
    tmp_path: Path,
) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    result = tools["WriteDocument"](
        path="report.docx",
        content="# New Title\n\nNew paragraph.",
        track_changes=True,
        change_author="AI Draft",
    )
    assert result["tracked_changes"] is True

    doc = Document(tmp_path / "report.docx")
    ins_elements = doc.element.body.findall(qn("w:p") + "/" + qn("w:ins"))
    assert len(ins_elements) >= 2
    assert all(el.get(qn("w:author")) == "AI Draft" for el in ins_elements)

    # Still readable as normal text -- tracked insertions aren't deletions.
    text = tools["ReadDocument"](path="report.docx")
    assert "New Title" in text
    assert "New paragraph." in text


def test_write_docx_track_changes_with_template_marks_old_content_deleted(
    tmp_path: Path,
) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="template.docx", content="# Old Title\n\nOld paragraph.")

    tools["WriteDocument"](
        path="redline.docx",
        content="# New Title\n\nNew paragraph.",
        template_path="template.docx",
        track_changes=True,
        change_author="AI Draft",
    )

    doc = Document(tmp_path / "redline.docx")
    del_text_elements = doc.element.body.iter(qn("w:delText"))
    deleted_texts = {el.text for el in del_text_elements}
    assert deleted_texts == {"Old Title", "Old paragraph."}

    ins_run_texts = {
        text_element.text
        for ins_element in doc.element.body.iter(qn("w:ins"))
        for text_element in ins_element.iter(qn("w:t"))
    }
    assert ins_run_texts == {"New Title", "New paragraph."}


_CONTRACT_CONTENT = (
    "# Report\n\n"
    "The total price is 100 dollars, due within 30 days of the invoice date.\n\n"
    "A second unrelated paragraph about widgets.\n"
)


def test_insert_docx_text_wraps_the_insertion_in_a_real_w_ins(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    result = tools["InsertDocumentText"](
        path="c.docx", text=" (extended)", context_before="30 days", author="Alice"
    )
    assert result["type"] == "insertion"
    assert result["author"] == "Alice"

    doc = Document(tmp_path / "c.docx")
    ins_elements = list(doc.element.body.iter(qn("w:ins")))
    assert len(ins_elements) == 1
    assert ins_elements[0].get(qn("w:author")) == "Alice"
    assert "".join(t.text or "" for t in ins_elements[0].iter(qn("w:t"))) == " (extended)"
    # The inserted text is invisible from python-docx's own paragraph.text
    # (it walks bare <w:r> children, not <w:ins>) until accepted -- this is
    # exactly the "reviewable, not silently final" property tracked
    # insertion exists for.
    assert " (extended)" not in doc.paragraphs[1].text


def test_delete_docx_text_wraps_the_deletion_in_a_real_w_del(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    result = tools["DeleteDocumentText"](path="c.docx", text="100 dollars", author="Bob")
    assert result["type"] == "deletion"

    doc = Document(tmp_path / "c.docx")
    del_elements = list(doc.element.body.iter(qn("w:del")))
    assert len(del_elements) == 1
    assert del_elements[0].get(qn("w:author")) == "Bob"
    assert "".join(t.text or "" for t in del_elements[0].iter(qn("w:delText"))) == "100 dollars"
    # Still present as a <w:delText>, not actually removed -- the text is
    # gone from python-docx's own paragraph.text (which skips w:del) but
    # not from the file itself.
    assert "100 dollars" not in doc.paragraphs[1].text


def test_replace_docx_text_marks_only_the_changed_portion(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    result = tools["ReplaceDocumentText"](path="c.docx", find="widgets", replace="gadgets")
    assert result["type"] == "replacement"

    doc = Document(tmp_path / "c.docx")
    deleted = {
        t.text for el in doc.element.body.iter(qn("w:del")) for t in el.iter(qn("w:delText"))
    }
    inserted = {t.text for el in doc.element.body.iter(qn("w:ins")) for t in el.iter(qn("w:t"))}
    assert deleted == {"widgets"}
    assert inserted == {"gadgets"}


def test_a_word_2007_file_takes_a_tracked_replacement(tmp_path: Path) -> None:
    """Word 2007 declares no ``w14``, the namespace of the paragraph IDs an edit adds."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    w14 = "http://schemas.microsoft.com/office/word/2010/wordml"
    path = tmp_path / "old.docx"
    Document().save(path)
    with zipfile.ZipFile(path) as package:
        parts = {name: package.read(name) for name in package.namelist()}
    parts["word/document.xml"] = f"""<w:document xmlns:ve="{mc}" xmlns:w="{w}"
xmlns:shape="urn:shape"><w:body>
<w:p><w:r><w:t>Delivery of 100 widgets</w:t></w:r></w:p>
<w:p><w:r><ve:AlternateContent><ve:Choice xmlns:wps="urn:shape" Requires="wps"/>
<ve:Fallback><w:t>shape</w:t></ve:Fallback></ve:AlternateContent></w:r></w:p>
</w:body></w:document>""".encode()
    with zipfile.ZipFile(path, "w") as package:
        for name, data in parts.items():
            package.writestr(name, data)

    _tools_by_name(tmp_path)["ReplaceDocumentText"](
        path="old.docx", find="widgets", replace="gadgets"
    )

    with zipfile.ZipFile(path) as package:
        root = parse_xml(package.read("word/document.xml"))
    assert [t.text for t in root.iter(qn("w:delText"))] == ["widgets"]
    assert root.nsmap["w14"] == w14
    assert root.get(f"{{{mc}}}Ignorable") == "w14"
    assert all(p.get(f"{{{w14}}}paraId") for p in root.iter(qn("w:p")))
    choice = next(root.iter(f"{{{mc}}}Choice"))
    assert choice.nsmap["wps"] == "urn:shape"


def test_accept_docx_tracked_changes_makes_insertions_permanent_and_removes_deletions(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)
    tools["InsertDocumentText"](path="c.docx", text=" (extended)", context_before="30 days")
    tools["DeleteDocumentText"](path="c.docx", text="100 dollars")

    result = tools["AcceptTrackedChanges"](path="c.docx")
    assert result["accepted"] == 2
    assert result["scope"] == "all"

    doc = Document(tmp_path / "c.docx")
    body_text = doc.paragraphs[1].text
    assert "100 dollars" not in body_text
    assert "30 days (extended)" in body_text


def test_reject_docx_tracked_changes_restores_the_original_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)
    tools["InsertDocumentText"](path="c.docx", text=" (extended)", context_before="30 days")
    tools["DeleteDocumentText"](path="c.docx", text="100 dollars")

    result = tools["RejectTrackedChanges"](path="c.docx")
    assert result["rejected"] == 2

    doc = Document(tmp_path / "c.docx")
    assert doc.paragraphs[1].text == (
        "The total price is 100 dollars, due within 30 days of the invoice date."
    )


def test_accept_docx_tracked_changes_can_be_scoped_to_one_author(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)
    tools["InsertDocumentText"](
        path="c.docx", text=" ALICE", context_before="30 days", author="Alice"
    )
    tools["InsertDocumentText"](
        path="c.docx", text=" BOB", context_before="invoice date", author="Bob"
    )

    result = tools["AcceptTrackedChanges"](path="c.docx", author="Alice")
    assert result["accepted"] == 1
    assert result["scope"] == "by_author"

    doc = Document(tmp_path / "c.docx")
    from docx.oxml.ns import qn

    remaining_ins_authors = {el.get(qn("w:author")) for el in doc.element.body.iter(qn("w:ins"))}
    assert remaining_ins_authors == {"Bob"}
    assert " ALICE" in doc.paragraphs[1].text


def test_insert_docx_text_requires_context_before(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    with pytest.raises(ValueError, match="context_before is required"):
        tools["InsertDocumentText"](path="c.docx", text="x", context_before="")


def test_delete_docx_text_raises_when_text_not_found(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    with pytest.raises(ValueError, match="not found"):
        tools["DeleteDocumentText"](path="c.docx", text="nonexistent phrase")


def test_delete_docx_text_raises_when_ambiguous_across_paragraphs(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="c.docx",
        content="Alpha repeated text here.\n\nBeta repeated text here too.\n",
    )

    with pytest.raises(ValueError, match="different paragraphs"):
        tools["DeleteDocumentText"](path="c.docx", text="repeated text")


def test_tracked_edit_tools_still_validate_against_wml_xsd(tmp_path: Path) -> None:
    # A real end-to-end confirmation that the tracked-change writers go
    # through the same validation gate WriteDocument does -- not just that
    # they produce *some* w:ins/w:del, but that the whole resulting tree
    # stays a schema-conformant document.
    from coscribe_ooxml import WORD_SCHEMA, ooxml_errors

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)
    tools["InsertDocumentText"](path="c.docx", text=" (extended)", context_before="30 days")
    tools["DeleteDocumentText"](path="c.docx", text="100 dollars")
    tools["ReplaceDocumentText"](path="c.docx", find="widgets", replace="gadgets")

    doc = Document(tmp_path / "c.docx")
    assert ooxml_errors(doc.element, schema_path=WORD_SCHEMA) == []


def test_insert_docx_text_with_track_changes_false_edits_silently(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    tools["InsertDocumentText"](
        path="c.docx", text=" (extended)", context_before="30 days", track_changes=False
    )

    doc = Document(tmp_path / "c.docx")
    assert list(doc.element.body.iter(qn("w:ins"))) == []
    assert "30 days (extended)" in doc.paragraphs[1].text


def test_delete_docx_text_with_track_changes_false_removes_outright(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    tools["DeleteDocumentText"](path="c.docx", text="100 dollars", track_changes=False)

    doc = Document(tmp_path / "c.docx")
    assert list(doc.element.body.iter(qn("w:del"))) == []
    assert "100 dollars" not in doc.paragraphs[1].text


def test_replace_docx_text_with_track_changes_false_edits_silently(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content=_CONTRACT_CONTENT)

    tools["ReplaceDocumentText"](
        path="c.docx", find="widgets", replace="gadgets", track_changes=False
    )

    doc = Document(tmp_path / "c.docx")
    assert list(doc.element.body.iter(qn("w:ins"))) == []
    assert list(doc.element.body.iter(qn("w:del"))) == []
    assert "gadgets" in doc.paragraphs[2].text
    assert "widgets" not in doc.paragraphs[2].text


def test_edit_tools_preserve_headers_footers_and_tables_write_docx_would_drop(
    tmp_path: Path,
) -> None:
    # The whole point of these in-place edit tools over WriteDocument's
    # regenerate-from-markdown model: content the markdown subset can't
    # represent (headers/footers, tables) must survive an edit untouched,
    # not get silently dropped.
    from docx import Document as DocxDocument

    path = tmp_path / "report.docx"
    doc = DocxDocument()
    doc.add_paragraph("The total price is 100 dollars, due within 30 days.")
    header = doc.sections[0].header
    header.paragraphs[0].text = "Acme Corp -- Confidential"
    footer = doc.sections[0].footer
    footer.paragraphs[0].text = "Page footer text"
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Qty"
    table.cell(1, 0).text = "Widgets"
    table.cell(1, 1).text = "5"
    doc.save(str(path))

    tools = _tools_by_name(tmp_path)
    tools["ReplaceDocumentText"](path="report.docx", find="100 dollars", replace="200 dollars")

    reopened = DocxDocument(str(path))
    assert reopened.sections[0].header.paragraphs[0].text == "Acme Corp -- Confidential"
    assert reopened.sections[0].footer.paragraphs[0].text == "Page footer text"
    assert reopened.tables[0].cell(0, 0).text == "Item"
    assert reopened.tables[0].cell(1, 0).text == "Widgets"
    assert reopened.tables[0].cell(1, 1).text == "5"
    # And the actual edit really happened, tracked -- collapseDiff trims the
    # tracked markup to just the changed word ("100" -> "200"), leaving the
    # shared "dollars" as plain, untracked text either side of it.
    from docx.oxml.ns import qn

    deleted = {
        t.text for el in reopened.element.body.iter(qn("w:del")) for t in el.iter(qn("w:delText"))
    }
    inserted = {
        t.text for el in reopened.element.body.iter(qn("w:ins")) for t in el.iter(qn("w:t"))
    }
    assert deleted == {"100"}
    assert inserted == {"200"}


@pytest.mark.real_libreoffice
@pytest.mark.skipif(not _libreoffice_actually_works(), reason="LibreOffice not usable here")
def test_write_docx_with_all_advanced_features_converts_cleanly_via_libreoffice(
    tmp_path: Path,
) -> None:
    """Real, non-mocked round trip: TOC + comment + page setup + tracked
    changes all in one document, converted through actual LibreOffice --
    catches OOXML corruption that a pure-Python structural check can miss."""
    state_dir = tmp_path / "state"
    tools = {
        tool.__name__: tool
        for tool in build_document_tools(tmp_path / "workspace", state_dir=state_dir)  # type: ignore[attr-defined]
    }
    tools["WriteDocument"](path="template.docx", content="# Draft\n\nOriginal content.")

    result = tools["WriteDocument"](
        path="final.docx",
        content=(
            "# Final Report\n\n[TOC]\n\n## Notes\n\nReviewed content. {{comment: looks good}}\n"
        ),
        template_path="template.docx",
        page_size="a4",
        orientation="landscape",
        track_changes=True,
        change_author="AI Draft",
        comment_author="Reviewer",
    )
    assert result["has_toc"] is True
    assert result["comments_added"] == 1
    assert result["tracked_changes"] is True
    assert result["preview_skipped_reason"] is None
    assert result["preview_path"] is not None


def test_document_paths_cannot_escape_workspace_root(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    with pytest.raises(PermissionError):
        tools["ReadDocument"](path="../outside.docx")
    with pytest.raises(PermissionError):
        tools["WriteDocument"](path="../outside.docx", content="# Hi")
    with pytest.raises(PermissionError):
        tools["ReadPdf"](path="../outside.pdf")
    with pytest.raises(PermissionError):
        tools["WritePdf"](path="../outside.pdf", content="Hi")


def test_read_tools_are_low_risk_write_tools_require_approval(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)

    for name in ("ReadDocument", "ReadPdf"):
        metadata = get_tool_metadata(tools[name])
        assert metadata.risk_category == "READ"
        assert metadata.requires_approval is False

    for name in (
        "WriteDocument",
        "WritePdf",
        "InsertDocumentText",
        "DeleteDocumentText",
        "ReplaceDocumentText",
        "AcceptTrackedChanges",
        "RejectTrackedChanges",
    ):
        metadata = get_tool_metadata(tools[name])
        assert metadata.risk_category == "WRITE_LOCAL"
        assert metadata.requires_approval is True


def _write_two_page_pdf(path: Path, page_one: str, page_two: str) -> None:
    styles = getSampleStyleSheet()
    SimpleDocTemplate(str(path)).build(
        [
            Paragraph(page_one, styles["Normal"]),
            PageBreak(),
            Paragraph(page_two, styles["Normal"]),
        ]
    )


def test_read_pdf_reads_only_the_requested_page_range(tmp_path: Path) -> None:
    _write_two_page_pdf(tmp_path / "report.pdf", "first page text", "second page text")
    tools = _tools_by_name(tmp_path)

    text = tools["ReadPdf"](path="report.pdf", start_page=2, end_page=2)

    assert text.split("\n\n")[0] == "--- Page 2 ---\nsecond page text"


def test_write_docx_and_write_pdf_skip_preview_without_state_dir(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)  # no state_dir passed

    docx_result = tools["WriteDocument"](path="report.docx", content="# Title")
    pdf_result = tools["WritePdf"](path="report.pdf", content="Title")

    for result in (docx_result, pdf_result):
        assert result["preview_path"] is None
        assert result["preview_skipped_reason"] == "no state_dir configured"


@pytest.mark.real_libreoffice
@pytest.mark.skipif(
    not _libreoffice_actually_works(),
    reason="LibreOffice not installed or not functional in this environment",
)
def test_write_docx_and_write_pdf_generate_real_previews_via_libreoffice(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    tools = {
        tool.__name__: tool
        for tool in build_document_tools(tmp_path / "workspace", state_dir=state_dir)  # type: ignore[attr-defined]
    }

    docx_result = tools["WriteDocument"](path="report.docx", content="# Title")
    pdf_result = tools["WritePdf"](path="report.pdf", content="Title")

    for result in (docx_result, pdf_result):
        assert result["preview_skipped_reason"] is None
        preview_path = state_dir / "previews" / result["preview_path"]
        assert preview_path.is_file()
        assert preview_path.stat().st_size > 0


def test_extra_writable_dir_lets_write_docx_land_outside_workspace(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    workspace = tmp_path / "workspace"
    tools = {
        tool.__name__: tool
        for tool in build_document_tools(workspace, extra_writable=[shared])  # type: ignore[attr-defined]
    }

    tools["WriteDocument"](path=str(shared / "report.docx"), content=DOCUMENT_CONTENT)

    assert "# Report" in tools["ReadDocument"](path=str(shared / "report.docx"))


def test_extra_readable_dir_rejects_write_docx(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    workspace = tmp_path / "workspace"
    tools = {
        tool.__name__: tool
        for tool in build_document_tools(workspace, extra_readable=[downloads])  # type: ignore[attr-defined]
    }

    with pytest.raises(PermissionError):
        tools["WriteDocument"](path=str(downloads / "report.docx"), content=DOCUMENT_CONTENT)


def _fonts_in(pdf_path: Path) -> set[str]:
    import re

    names = re.findall(rb"/BaseFont\s*/(?:[A-Z]{6}\+)?([A-Za-z0-9_-]+)", pdf_path.read_bytes())
    return {name.decode() for name in names}


def test_write_pdf_renders_chinese_text_instead_of_black_boxes(tmp_path: Path) -> None:
    """Real bug: reportlab's built-in fonts have no Chinese glyphs, so a
    Chinese report came out as rows of black boxes -- with no error."""
    from coscribe.tools.office.pdf import fonts as documents

    if documents._pdf_cjk_font() is None:  # no Chinese-capable font on this machine
        pytest.skip("no CJK font available")
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}
    tools["WritePdf"](
        path="季度 报告.pdf",
        content=(
            "# 季度分析\n\n本季度**销售额**增长。\n\n"
            "| 地区 | 说明 |\n| --- | --- |\n| 华东 | 领先 |\n"
        ),
    )

    fonts = _fonts_in(tmp_path / "季度 报告.pdf")
    assert fonts - {"Helvetica", "Helvetica-Bold", "ZapfDingbats"}, fonts
    text = tools["ReadPdf"](path="季度 报告.pdf")
    assert "季度分析" in text and "销售额" in text and "华东" in text


def test_write_pdf_keeps_helvetica_for_text_without_chinese(tmp_path: Path) -> None:
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}
    tools["WritePdf"](path="plain.pdf", content="# Title\n\nSome **bold** text.\n")

    assert _fonts_in(tmp_path / "plain.pdf") <= {"Helvetica", "Helvetica-Bold", "ZapfDingbats"}


def test_table_layout_keeps_a_short_label_on_one_line_beside_long_text() -> None:
    from coscribe.tools.office.table_layout import _table_layout, _text_width_em

    rows = [["地区", "这是一个很长很长很长的说明文字" * 3]]
    _, widths = _table_layout(rows, 450, [9], padding=12)

    assert abs(sum(widths) - 450) < 0.01
    assert widths[0] >= _text_width_em("地区") * 9 + 12


def test_table_layout_keeps_a_three_character_label_whole_beside_a_paragraph() -> None:
    from coscribe.tools.office.table_layout import _table_layout, _text_width_em

    note = "毛利率仅 31.52%，未达到上季度提出的回升到 33% 以上的要求" * 2
    rows = [["品类", "说明"], ["控制器", note]]
    _, widths = _table_layout(rows, 432, [11], padding=12)

    assert widths[0] >= _text_width_em("控制器") * 11 + 12


def test_table_layout_steps_the_font_down_before_breaking_numbers() -> None:
    from coscribe.tools.office.table_layout import _table_layout

    rows = [["a", "23,457,888.42", "8,505,822.62", "24,350,000.00", "11,111,111.11"]]

    assert _table_layout(rows, 1000, [11, 10, 9], padding=12)[0] == 11
    assert _table_layout(rows, 380, [11, 10, 9], padding=12)[0] == 10
    assert _table_layout(rows, 350, [11, 10, 9], padding=12)[0] == 9


def test_table_layout_measures_a_header_row_bold_so_its_words_stay_whole() -> None:
    """Writers set the header row bold without markup; measured plain, "Shipments" got a
    column a little too narrow and broke as "Shipment" / "s"."""
    from coscribe.tools.office.table_layout import _cell_width_em, _table_layout

    rows = [["Measure", "On-time delivery", "Shipments", "Cost per shipment", "Complaints"]]
    total = 451.0
    _, plain = _table_layout(rows, total, [11], padding=12)
    _, bold = _table_layout(rows, total, [11], padding=12, header=True)

    assert (
        min(
            width - (_cell_width_em(cell, pieces=True, bold=True) * 11 + 12)
            for width, cell in zip(bold, rows[0], strict=True)
        )
        >= -0.01
    )
    assert plain != bold


_REGION_TABLE = """\
| 区域 | 有效订单数 | 净收入(元) | 毛利(元) | 毛利率 | Q3 目标(元) | 达成率 |
| --- | --- | --- | --- | --- | --- | --- |
| 华东 | 258 | 6,985,328.30 | 2,573,966.99 | 36.85% | 7,500,000.00 | 93.14% |
| 华南 | 126 | 4,035,249.67 | 1,427,260.97 | 35.37% | 3,600,000.00 | 112.09% |
| **合计** | **773** | **23,457,888.42** | **8,505,822.62** | **36.26%** \
| **24,350,000.00** | **96.34%** |
"""


def test_write_docx_table_gives_amounts_their_width_and_aligns_them_right(
    tmp_path: Path,
) -> None:
    """A 7-column money table came out with equal columns: every amount
    broke in two ("6,985,328." / "30") while the region column sat empty."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    from coscribe.tools.office.table_layout import _cell_width_em

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content=f"# 区域\n\n{_REGION_TABLE}")

    document = Document(str(tmp_path / "r.docx"))
    section = document.sections[0]
    text_width = (section.page_width - section.left_margin - section.right_margin) / 12700
    table = document.tables[0]
    widths = [column.width.pt for column in table.columns]
    font_size = table.rows[1].cells[2].paragraphs[0].runs[0].font.size.pt
    assert font_size < 11
    assert abs(sum(widths) - text_width) < 1
    assert widths[2] >= _cell_width_em("**23,457,888.42**") * font_size + 12 - 0.5
    assert widths[0] < widths[2]
    assert [cell.width.pt for cell in table.rows[1].cells] == pytest.approx(widths, abs=0.05)

    alignments = [cell.paragraphs[0].alignment for cell in table.rows[1].cells]
    assert alignments[0] is None
    assert all(a == WD_ALIGN_PARAGRAPH.RIGHT for a in alignments[1:])
    assert all(run.bold for cell in table.rows[0].cells for run in cell.paragraphs[0].runs)
    assert not any(run.bold for run in table.rows[1].cells[0].paragraphs[0].runs)
    assert (
        table.rows[0]._tr.trPr.find(  # noqa: SLF001
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblHeader"
        )
        is not None
    )


def test_write_docx_keeps_two_tables_in_a_row_apart(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="t.docx", content="| a | b |\n\n| c | d | e |\n")

    body = Document(str(tmp_path / "t.docx")).element.body
    assert [child.tag.rsplit("}", 1)[1] for child in body][:3] == ["tbl", "p", "tbl"]


def test_write_docx_table_without_a_separator_row_has_no_header(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="t.docx", content="| a | 1 |\n| b | 2 |\n")

    table = Document(str(tmp_path / "t.docx")).tables[0]
    assert not any(run.bold for run in table.rows[0].cells[0].paragraphs[0].runs)
    assert table.rows[0]._tr.trPr is None  # noqa: SLF001


def test_write_docx_sizes_tables_for_the_page_it_sets(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="l.docx", content=_REGION_TABLE, page_size="a4", orientation="landscape"
    )

    document = Document(str(tmp_path / "l.docx"))
    section = document.sections[0]
    text_width = (section.page_width - section.left_margin - section.right_margin) / 12700
    assert sum(c.width.pt for c in document.tables[0].columns) == pytest.approx(text_width, abs=1)


@pytest.mark.real_libreoffice
@pytest.mark.skipif(not _libreoffice_actually_works(), reason="LibreOffice not usable here")
def test_write_docx_amounts_stay_on_one_line_when_rendered(tmp_path: Path) -> None:

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content=_REGION_TABLE)
    convert_with_libreoffice(tmp_path / "r.docx", tmp_path)
    text = tools["ReadPdf"](path="r.pdf")

    for amount in ("6,985,328.30", "23,457,888.42", "24,350,000.00", "112.09%"):
        assert amount in text


_CHART_DATA = "| Month | Revenue |\n| --- | --- |\n| Jan | 120 |\n| Feb | 135 |"


def _body_texts(path: Path) -> list[str]:
    """Document order of the body: paragraph text, with a chart or picture
    shown as a marker."""
    out: list[str] = []
    for paragraph in Document(str(path)).paragraphs:
        xml = paragraph._p.xml
        if "drawingml/2006/chart" in xml:
            out.append("[chart]")
        elif "<pic:pic" in xml:
            out.append("[picture]")
        else:
            out.append(paragraph.text)
    return out


def test_add_docx_chart_lands_after_the_named_paragraph_and_keeps_the_rest(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="r.docx", content="# Report\n\nIntro.\n\n## Trend\n\nBody.\n\n## End\n"
    )

    result = tools["AddDocumentChart"](
        path="r.docx",
        chart_type="bar",
        data=_CHART_DATA,
        title="Revenue",
        after_text="Trend",
        caption="Figure 1",
    )

    assert result["path"] == "r.docx"
    assert _body_texts(tmp_path / "r.docx") == [
        "Report",
        "Intro.",
        "Trend",
        "[chart]",
        "Figure 1",
        "Body.",
        "End",
    ]
    names = zipfile.ZipFile(tmp_path / "r.docx").namelist()
    assert "word/charts/chart1.xml" in names
    assert "word/embeddings/Microsoft_Excel_Sheet1.xlsx" in names


def test_add_docx_chart_twice_makes_two_distinct_charts(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content="Intro.")

    tools["AddDocumentChart"](path="r.docx", chart_type="line", data=_CHART_DATA)
    tools["AddDocumentChart"](path="r.docx", chart_type="pie", data=_CHART_DATA)

    names = zipfile.ZipFile(tmp_path / "r.docx").namelist()
    assert "word/charts/chart1.xml" in names
    assert "word/charts/chart2.xml" in names
    assert _body_texts(tmp_path / "r.docx") == ["Intro.", "[chart]", "[chart]"]


def test_add_docx_chart_refuses_an_ambiguous_or_missing_anchor(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content="Sales one.\n\nSales two.\n")

    with pytest.raises(ValueError, match="2 paragraphs"):
        tools["AddDocumentChart"](
            path="r.docx", chart_type="bar", data=_CHART_DATA, after_text="Sales"
        )
    with pytest.raises(ValueError, match="No paragraph"):
        tools["AddDocumentChart"](
            path="r.docx", chart_type="bar", data=_CHART_DATA, after_text="Nowhere"
        )
    assert _body_texts(tmp_path / "r.docx") == ["Sales one.", "Sales two."]


def test_add_docx_chart_accepts_thousands_separators(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content="Intro.")

    tools["AddDocumentChart"](
        path="r.docx", chart_type="bar", data="| M | V |\n|--|--|\n| a | 1,200 |\n| b | 3,400 |"
    )

    assert "1200" in zipfile.ZipFile(tmp_path / "r.docx").read("word/charts/chart1.xml").decode()


def test_add_docx_chart_writes_large_axis_values_with_separators(tmp_path: Path) -> None:
    """A revenue chart's axis read 8000000 / 6000000; the values keep their
    decimals, only the axis labels are formatted."""
    import re

    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content="Intro.")
    tools["AddDocumentChart"](
        path="r.docx", chart_type="bar", data="| 区域 | 净收入 |\n|--|--|\n| 华东 | 6985328.30 |"
    )
    tools["AddDocumentChart"](
        path="r.docx", chart_type="bar", data="| M | V |\n|--|--|\n| a | 12 |"
    )

    with zipfile.ZipFile(tmp_path / "r.docx") as z:
        large, small = (z.read(f"word/charts/chart{i}.xml").decode() for i in (1, 2))
    value_axis = re.search(r"<c:valAx>.*</c:valAx>", large, re.S)
    assert value_axis and '<c:numFmt formatCode="#,##0" sourceLinked="0"/>' in value_axis.group()
    assert "<c:v>6985328.3</c:v>" in large
    assert "c:numFmt" not in re.search(r"<c:valAx>.*</c:valAx>", small, re.S).group()  # type: ignore[union-attr]


def test_add_docx_image_puts_a_picture_after_the_named_paragraph(tmp_path: Path) -> None:
    from PIL import Image

    Image.new("RGB", (400, 200), "red").save(tmp_path / "logo.png")
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content="Top.\n\nBottom.\n")

    tools["AddDocumentImage"](path="r.docx", image_path="logo.png", after_text="Top.", width=3.0)

    assert _body_texts(tmp_path / "r.docx") == ["Top.", "[picture]", "Bottom."]
    shape = Document(str(tmp_path / "r.docx")).inline_shapes[0]
    assert shape.width == 3 * 914400
    assert shape.height == int(1.5 * 914400)


def test_add_docx_image_rejects_a_file_that_is_not_an_image(tmp_path: Path) -> None:
    (tmp_path / "notes.png").write_text("not an image")
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="r.docx", content="Top.")

    with pytest.raises(ValueError, match="not a PNG"):
        tools["AddDocumentImage"](path="r.docx", image_path="notes.png")


def test_write_docx_fills_a_large_table_in_reasonable_time(tmp_path: Path) -> None:
    """python-docx's table.cell() rebuilds the whole grid per call, which
    made a 400-row table take 36 s; a 1,500-row one never finished."""
    import time

    rows = "\n".join(f"| r{i} | 部门{i % 7} | {i * 3.14:.2f} |" for i in range(800))
    content = f"| id | dept | amount |\n| --- | --- | --- |\n{rows}"
    tools = _tools_by_name(tmp_path)

    started = time.monotonic()
    tools["WriteDocument"](path="big.docx", content=content)
    elapsed = time.monotonic() - started

    table = Document(str(tmp_path / "big.docx")).tables[0]
    assert len(table.rows) == 801
    assert [c.text for c in table.rows[800].cells] == ["r799", "部门1", "2508.86"]
    assert elapsed < 20


def test_add_docx_chart_starts_a_column_axis_at_zero_and_uses_the_text_font(tmp_path: Path) -> None:
    """Shipments of 41,200 to 44,600 drew on an axis from 39,000, and the chart's text fell
    back to a serif font."""
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](path="c.docx", content="# Report\n\nText.")
    data = (
        "| Month | Shipments |\n| --- | --- |\n| July | 41200 |\n"
        "| August | 42600 |\n| September | 44600 |"
    )
    tools["AddDocumentChart"](path="c.docx", chart_type="bar", data=data, title="Shipments")
    tools["AddDocumentChart"](path="c.docx", chart_type="line", data=data, title="Trend")

    with zipfile.ZipFile(tmp_path / "c.docx") as package:
        bar, line = (package.read(f"word/charts/chart{n}.xml").decode() for n in (1, 2))

    assert '<c:min val="0"/>' in bar
    assert '<c:min val="0"/>' not in line
    assert '<a:latin typeface="Calibri"/>' in bar


def test_write_docx_paragraph_after_a_table_has_space_above(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WriteDocument"](
        path="t.docx", content="| a | b |\n| --- | --- |\n| 1 | 2 |\n\nThe budget is fixed.\n"
    )

    document = Document(tmp_path / "t.docx")
    after = next(p for p in document.paragraphs if p.text == "The budget is fixed.")

    assert after.paragraph_format.space_before is not None
    assert after.paragraph_format.space_before.pt >= 6


@pytest.mark.parametrize("part", ["[Content_Types].xml", "word/_rels/document.xml.rels"])
def test_comment_package_rejects_document_types(tmp_path: Path, part: str) -> None:
    from coscribe.tools.office.docx._review import add_comments

    source = tmp_path / "plain.docx"
    Document().save(str(source))
    target = io.BytesIO()
    with zipfile.ZipFile(source) as plain, zipfile.ZipFile(target, "w") as archive:
        for name in plain.namelist():
            data = plain.read(name)
            if name == part:
                data = data.replace(b"?>", b"?><!DOCTYPE x>", 1)
            archive.writestr(name, data)
    with pytest.raises(ValueError, match="DOCTYPE"):
        add_comments(target.getvalue(), "Ana", {0: "Check"})
