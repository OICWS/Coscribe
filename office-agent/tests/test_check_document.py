"""CheckDocument: one read-only check of a finished office file, its findings by location in one
shape, and a check that could not run named with its reason rather than passed."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest
from pptx import Presentation
from pptx.util import Emu

from coscribe import tool_titles
from coscribe.runtime import get_tool_metadata
from coscribe.tools import _check_document
from coscribe.tools._check_document import build_check_document_tools
from coscribe.tools._thumbnail import NO_OFFICE_PROGRAM
from tests.test_page_check import _FULL, _pdf
from tests.tools.office.pptx.helpers import _tools_by_name

_A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _check(root: Path, path: str) -> dict[str, Any]:
    (tool,) = build_check_document_tools(root, state_dir=root / ".state")
    result: dict[str, Any] = tool(path=path)
    return result


def _deck(root: Path, name: str = "deck.pptx", slides: int = 1) -> Path:
    content = "\n---\n".join(f"# Slide {n}\n- a point" for n in range(1, slides + 1))
    _tools_by_name(root)["WritePresentation"](path=name, content=content)
    return root / name


def test_a_clean_deck_has_no_findings(tmp_path: Path) -> None:
    _deck(tmp_path)

    report = _check(tmp_path, "deck.pptx")

    assert report == {
        "path": "deck.pptx",
        "checked": ["package", "slides"],
        "not_checked": {},
        "findings": [],
    }


def test_a_deck_is_checked_slide_by_slide(tmp_path: Path) -> None:
    path = _deck(tmp_path, slides=3)
    prs = Presentation(str(path))
    prs.slides[1].element.set("show", "0")
    box = prs.slides[2].shapes.add_textbox(prs.slide_width - Emu(100), 0, Emu(3_000_000), 400_000)
    box.text_frame.text = "This sentence starts at the right edge of the slide"
    run = prs.slides[0].shapes.add_textbox(0, 0, 100, 100).text_frame.paragraphs[0].add_run()
    run.text, run.font.name = "fancy", "Comic Sans MS"
    prs.save(str(path))

    findings = _check(tmp_path, "deck.pptx")["findings"]

    off = [f for f in findings if f["severity"] == "error"]
    assert [f["where"] for f in off] == [{"slide": 3}]
    assert "runs past the right edge" in off[0]["problem"]
    hidden = next(f for f in findings if "hidden" in f["problem"])
    assert hidden["where"] == {"slide": 2} and hidden["fix"]
    fonts = next(f for f in findings if f["where"] == {"part": "fonts"})
    assert fonts["evidence"] == "Comic Sans MS" and fonts["severity"] == "warning"


@pytest.mark.parametrize("place", ["group", "nested", "table", "grouped table"])
@pytest.mark.parametrize("font", ["Budget Brand Sans", "Arial", "+mn-lt"])
def test_a_font_is_named_wherever_its_text_stands(tmp_path: Path, place: str, font: str) -> None:
    path = _deck(tmp_path)
    prs = Presentation(str(path))
    shapes = prs.slides[0].shapes
    box = (Emu(914400), Emu(3000000), Emu(3000000), Emu(500000))
    if "table" in place:
        frame = shapes.add_table(1, 1, *box)
        text = frame.table.cell(0, 0).text_frame
        if place == "grouped table":
            shapes.add_group_shape()._element.append(frame._element)
    else:
        group = shapes.add_group_shape()
        group = group.shapes.add_group_shape() if place == "nested" else group
        text = group.shapes.add_textbox(*box).text_frame
    run = text.paragraphs[0].add_run()
    run.text, run.font.name = "Total", font
    prs.save(str(path))

    named = [
        f["evidence"]
        for f in _check(tmp_path, "deck.pptx")["findings"]
        if f["where"] == {"part": "fonts"}
    ]
    assert named == ([font] if font == "Budget Brand Sans" else [])


def test_a_group_moved_on_the_slide_is_checked_where_it_is_drawn(tmp_path: Path) -> None:
    path = _deck(tmp_path)
    prs = Presentation(str(path))
    group = prs.slides[0].shapes.add_group_shape()
    box = group.shapes.add_textbox(Emu(500_000), Emu(3_000_000), Emu(3_000_000), Emu(400_000))
    box.text_frame.text = "A caption inside a group"
    group.left = prs.slide_width - Emu(1_000_000)  # the group's frame moves; its children don't
    prs.save(str(path))

    findings = _check(tmp_path, "deck.pptx")["findings"]

    assert any("A caption inside a group" in f["problem"] for f in findings)
    assert "runs past the right edge" in findings[0]["problem"]


def _group_with_caption(tmp_path: Path, left: int, width: int, caption_left: int) -> Any:
    path = _deck(tmp_path)
    prs = Presentation(str(path))
    group = prs.slides[0].shapes.add_group_shape()
    box = group.shapes.add_textbox(Emu(caption_left), Emu(3_000_000), Emu(1_000_000), 400_000)
    box.text_frame.text = "Caption"
    group.shapes.add_shape(1, Emu(left), Emu(2_000_000), Emu(width), Emu(100_000))
    return prs, group


def test_a_flipped_or_turned_group_is_checked_as_drawn(tmp_path: Path) -> None:
    # The group spans 11,000,000-15,000,000 on a 12,192,000-wide slide; its caption sits at its
    # left, on the slide, so only the flip or the half turn carries it past the right edge.
    for setting in ({"flipH": "1"}, {"rot": str(180 * 60000)}):
        prs, group = _group_with_caption(tmp_path, 11_000_000, 4_000_000, 11_000_000)
        for name, value in setting.items():
            group._element.grpSpPr.find(f"{{{_A}}}xfrm").set(name, value)
        prs.save(str(tmp_path / "deck.pptx"))

        findings = _check(tmp_path, "deck.pptx")["findings"]

        assert any('"Caption"' in f["problem"] and "right edge" in f["problem"] for f in findings)


def test_a_group_inside_a_group_without_a_place_is_still_moved(tmp_path: Path) -> None:
    prs, group = _group_with_caption(tmp_path, 0, 2_000_000, 0)
    outer = prs.slides[0].shapes.add_group_shape()
    outer._element.append(group._element)
    outer._element.grpSpPr.remove(outer._element.grpSpPr.find(f"{{{_A}}}xfrm"))
    group.left = Emu(11_800_000)
    prs.save(str(tmp_path / "deck.pptx"))

    findings = _check(tmp_path, "deck.pptx")["findings"]

    assert any('"Caption"' in f["problem"] and "right edge" in f["problem"] for f in findings)


def test_a_placeholder_placed_by_its_layout_is_checked(tmp_path: Path) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])  # Title Only: the title inherits its place
    title = slide.shapes.title
    title.text = "Quarterly results"
    assert title._element.spPr.find(f"{{{_A}}}xfrm") is None
    over = slide.shapes.add_textbox(title.left, title.top, title.width, title.height)
    over.text_frame.text = "Draft, do not circulate"
    prs.save(str(tmp_path / "plain.pptx"))

    findings = _check(tmp_path, "plain.pptx")["findings"]

    assert any("may overlap" in f["problem"] and f["severity"] == "warning" for f in findings)
    assert not any("drawn over each other" in f["problem"] for f in findings)


def test_heavy_media_names_the_largest_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx import check

    path = _deck(tmp_path)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("ppt/media/big.png", b"x" * 3_000_000)
    monkeypatch.setattr(check, "DELIVERY_MEDIA_ADVISORY_BYTES", 1_000_000)

    findings = _check(tmp_path, "deck.pptx")["findings"]

    (media,) = [f for f in findings if f["where"].get("part") == "media"]

    assert media["problem"].startswith("pictures and media add up to 3.0 MB")
    assert media["evidence"] == "ppt/media/big.png (3.0 MB)"


def test_a_damaged_package_is_an_error_and_stops_the_rest(tmp_path: Path) -> None:
    shutil.copy(_deck(tmp_path), tmp_path / "dup.pptx")
    with zipfile.ZipFile(tmp_path / "dup.pptx", "a") as archive:
        archive.writestr("ppt/slides/slide1.xml", b"<p:sld/>")
    (tmp_path / "notes.docx").write_text("not a package", encoding="utf-8")

    doubled = _check(tmp_path, "dup.pptx")
    not_office = _check(tmp_path, "notes.docx")

    assert doubled["checked"] == ["package"]
    assert doubled["not_checked"] == {"the rest": "the file is not a whole Office file"}
    (finding,) = doubled["findings"]
    assert finding["severity"] == "error"
    assert finding["evidence"] == "ppt/slides/slide1.xml"
    assert not_office["findings"][0]["problem"].startswith("the file is not an Office file")
    assert "the rest" in not_office["not_checked"]


def _with_header(root: Path, edits: dict[str, tuple[str, str]]) -> Path:
    """A Word file with two sections, each with a first and a default header and a footer."""
    from docx import Document

    document = Document()
    document.add_section()
    for section in document.sections:
        section.different_first_page_header_footer = True
        for story in (section.header, section.first_page_header, section.footer):
            story.is_linked_to_previous = False
            story.paragraphs[0].text = "ACME"
    document.save(str(root / "plain.docx"))
    path = root / "report.docx"
    with zipfile.ZipFile(root / "plain.docx") as source, zipfile.ZipFile(path, "w") as target:
        for name in source.namelist():
            text = source.read(name).decode("utf-8", "surrogateescape")
            if name in edits:
                assert edits[name][0] in text
                text = text.replace(*edits[name], 1)
            target.writestr(name, text.encode("utf-8", "surrogateescape"))
    return path


_FOOTER = "application/vnd.openxmlformats-officedocument.wordprocessingml.footer"


@pytest.mark.parametrize(
    ("part", "old", "new", "problem", "where"),
    [
        (
            "[Content_Types].xml",
            "</Types>",
            f'<Override PartName="/word/Footer1.xml" ContentType="{_FOOTER}+xml"/></Types>',
            "parts of the file are declared twice",
            "word/footer1.xml",
        ),
        (
            "[Content_Types].xml",
            f"{_FOOTER}+xml",
            f"{_FOOTER}1+xml",
            "a footer is declared as another kind of part",
            "word/footer1.xml",
        ),
        (
            "word/document.xml",
            '<w:headerReference w:type="first"',
            '<w:headerReference w:type="default"',
            "a section has 2 default headers",
            "section 1",
        ),
    ],
)
def test_a_header_or_footer_word_cannot_read_is_named(
    tmp_path: Path, part: str, old: str, new: str, problem: str, where: str
) -> None:
    _with_header(tmp_path, {part: (old, new)})

    (finding,) = [
        f for f in _check(tmp_path, "report.docx")["findings"] if f["severity"] == "error"
    ]

    assert finding["problem"].startswith(problem)
    assert finding["evidence"] == where


def test_a_first_and_a_default_header_in_each_section_are_right(tmp_path: Path) -> None:
    _with_header(tmp_path, {})

    findings = _check(tmp_path, "report.docx")["findings"]

    assert not any(f["severity"] == "error" for f in findings)


def test_a_check_that_cannot_read_the_file_is_not_checked_not_failed(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "odd.pptx", "w") as archive:
        archive.writestr("hello.txt", "a zip, but no deck in it")

    report = _check(tmp_path, "odd.pptx")

    assert report["checked"] == ["package"]
    assert report["not_checked"]["slides"].startswith("it could not be read (")
    assert report["findings"] == []


def test_a_pdf_is_checked_page_by_page(tmp_path: Path) -> None:
    _pdf(tmp_path / "report.pdf", [_FULL, [], _FULL])
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 nothing else")

    report = _check(tmp_path, "report.pdf")
    broken = _check(tmp_path, "broken.pdf")

    assert report["checked"] == ["layout"] and report["pages"] == 3
    assert [f["where"] for f in report["findings"]] == [{"page": 2}]
    assert broken["checked"] == [] and "layout" in broken["not_checked"]
    assert "pages" not in broken


def test_a_word_or_excel_file_is_laid_out_by_the_office_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docx import Document

    Document().save(str(tmp_path / "letter.docx"))
    laid_out: list[Path] = []

    def office(file_path: Path, pdf_path: Path, state_dir: Path | None) -> str:
        laid_out.append(file_path)
        _pdf(pdf_path, [_FULL, []])
        return "Word"

    monkeypatch.setattr(_check_document, "lay_out_as_pdf", office)
    report = _check(tmp_path, "letter.docx")

    assert laid_out == [tmp_path / "letter.docx"]
    assert report["checked"] == ["package", "review", "layout"] and report["pages"] == 2
    assert [f["where"] for f in report["findings"]] == [{"page": 2}]


def test_without_an_office_program_the_layout_is_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openpyxl import Workbook

    Workbook().save(str(tmp_path / "book.xlsx"))
    monkeypatch.setattr(_check_document, "lay_out_as_pdf", lambda *_: None)

    report = _check(tmp_path, "book.xlsx")

    assert report["checked"] == ["package", "cells"]
    assert report["not_checked"] == {"layout": NO_OFFICE_PROGRAM}
    assert report["findings"] == []


@pytest.fixture
def no_office(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_check_document, "lay_out_as_pdf", lambda *_: None)


@pytest.mark.usefixtures("no_office")
def test_a_workbook_is_checked_cell_by_cell_without_being_written(tmp_path: Path) -> None:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Q1"
    sheet["A1"], sheet["A2"], sheet["A3"] = 10, 0, "=A1/A2"
    sheet["B1"] = 123456789012
    sheet.column_dimensions["B"].width = 3
    sheet["C1"], sheet["C2"], sheet["C3"] = "=A1*2", 7, "=A1*3"
    book.save(str(tmp_path / "book.xlsx"))
    before = (tmp_path / "book.xlsx").read_bytes()

    findings = _check(tmp_path, "book.xlsx")["findings"]

    assert (tmp_path / "book.xlsx").read_bytes() == before
    by_cell = {f["where"].get("cell"): f for f in findings}
    assert by_cell["A3"]["problem"] == "the formula shows #DIV/0!"
    assert by_cell["A3"]["evidence"] == "=A1/A2" and by_cell["A3"]["severity"] == "error"
    assert by_cell["B1"]["problem"].startswith("prints as ###")
    assert by_cell["B1"]["fix"] == "widen column B"
    assert by_cell["C2"]["severity"] == "warning"
    assert all(f["where"]["sheet"] == "Q1" for f in findings)


@pytest.mark.usefixtures("no_office")
def test_formulas_the_engine_could_not_compute_are_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openpyxl import Workbook

    from coscribe.tools.office.xlsx import check

    Workbook().save(str(tmp_path / "book.xlsx"))
    unchecked = {"status": "success", "unchecked": {"cells": ["S!A1"], "why": "no such function"}}
    monkeypatch.setattr(check, "recalculate", lambda _, **kw: unchecked)
    partly = _check(tmp_path, "book.xlsx")["not_checked"]
    monkeypatch.setattr(
        check, "recalculate", lambda _, **kw: {"status": "skipped", "skipped_reason": "x"}
    )
    skipped = _check(tmp_path, "book.xlsx")["not_checked"]

    assert partly["some formulas"] == "S!A1: no such function"
    assert skipped["formulas"].startswith("x; the sheets were checked with the values last saved")


@pytest.mark.usefixtures("no_office")
def test_tracked_changes_and_open_comments_left_in_a_word_file(tmp_path: Path) -> None:
    from coscribe.tools.office.document_tools import build_document_tools

    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}
    tools["WriteDocument"](
        path="c.docx",
        content="# Terms\n\nThe price is 100 dollars. {{comment: Final price?}}\n",
        comment_author="Ana Lee",
    )
    tools["DeleteDocumentText"](path="c.docx", text="100 dollars")

    findings = _check(tmp_path, "c.docx")["findings"]

    changes, comments = findings
    assert changes["where"] == {"part": "tracked changes"}
    assert changes["problem"] == "1 tracked changes are still in the document"
    assert changes["evidence"] == "deleted '100 dollars' under 'Terms'"
    assert comments["where"] == {"part": "comments"}
    assert comments["evidence"].startswith("Ana Lee on ")
    assert comments["evidence"].endswith(": 'Final price?'")


@pytest.mark.usefixtures("no_office")
def test_tracked_changes_in_a_footer_count_too(tmp_path: Path) -> None:
    from docx import Document
    from docx.oxml import parse_xml

    document = Document()
    document.add_paragraph("A clean body.")
    footer = document.sections[0].footer.paragraphs[0]
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    footer._p.append(
        parse_xml(
            f'<w:del xmlns:w="{w}" w:id="1" w:author="Ana" w:date="2026-12-01T00:00:00Z">'
            "<w:r><w:delText>Draft</w:delText></w:r></w:del>"
        )
    )
    document.save(str(tmp_path / "clean.docx"))

    (changes,) = _check(tmp_path, "clean.docx")["findings"]

    assert changes["problem"] == "1 tracked changes are still in the document"
    assert changes["evidence"] == "1 in footer1"


@pytest.mark.usefixtures("no_office")
def test_a_tracked_table_grid_change_counts(tmp_path: Path) -> None:
    from docx import Document
    from docx.oxml import parse_xml

    document = Document()
    grid = document.add_table(rows=1, cols=2)._tbl.tblGrid
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    grid.append(
        parse_xml(
            f'<w:tblGridChange xmlns:w="{w}" w:id="7"><w:tblGrid>'
            '<w:gridCol w:w="4000"/></w:tblGrid></w:tblGridChange>'
        )
    )
    document.save(str(tmp_path / "table.docx"))

    (changes,) = _check(tmp_path, "table.docx")["findings"]

    assert changes["problem"] == "1 tracked changes are still in the document"


def test_many_findings_are_counted_past_the_listed_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _deck(tmp_path)
    many = [{"severity": "warning", "where": {"slide": 1}, "problem": str(n)} for n in range(45)]
    monkeypatch.setattr(_check_document, "deck_findings", lambda _: many)

    report = _check(tmp_path, "deck.pptx")

    assert len(report["findings"]) == 40
    assert report["findings_not_listed"] == 5


def test_other_files_and_missing_ones_are_refused(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")

    with pytest.raises(ValueError, match="Word, Excel, PowerPoint and PDF"):
        _check(tmp_path, "notes.txt")
    with pytest.raises(ValueError, match="No such file"):
        _check(tmp_path, "gone.pptx")


def test_it_reads_without_asking_and_takes_the_old_deck_check_names(tmp_path: Path) -> None:
    (tool,) = build_check_document_tools(tmp_path)
    metadata = get_tool_metadata(tool)

    assert tool.__name__ == "CheckDocument"
    assert metadata.risk_category == "READ" and metadata.category == "documents"
    assert tool_titles.current_tool_name("CheckPresentation") == "CheckDocument"
    assert tool_titles.current_tool_name("check_pptx_delivery") == "CheckDocument"


# The memo of issue #1326, which the app's PDF once put on two pages.
_MEMO_DOC = Path(__file__).parent / "fixtures" / "memo-doc.md"


def test_a_doc_is_laid_out_as_its_word_export_and_its_pages_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docx import Document

    shutil.copy(_MEMO_DOC, tmp_path / "memo.md")
    laid_out: list[str] = []

    def office(file_path: Path, pdf_path: Path, state_dir: Path | None) -> str:
        laid_out.append("\n".join(p.text for p in Document(str(file_path)).paragraphs))
        _pdf(pdf_path, [_FULL, [(72, 700, "Action requested")]])
        return "Word"

    monkeypatch.setattr(_check_document, "lay_out_as_pdf", office)
    report = _check(tmp_path, "memo.md")

    assert "Action requested" in laid_out[0] and "coscribe: doc" not in laid_out[0]
    assert report["checked"] == ["layout"] and report["pages"] == 2
    assert [f["problem"] for f in report["findings"]] == ["the last page holds only a line or two"]
    assert sorted(tmp_path.iterdir()) == [tmp_path / "memo.md"]


def test_markdown_that_is_not_a_doc_is_refused(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_text("# Notes\n\nPlain markdown.\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Word, Excel, PowerPoint and PDF files and Docs"):
        _check(tmp_path, "notes.md")


def test_a_doc_without_an_office_program_is_not_counted(tmp_path: Path, no_office: None) -> None:
    shutil.copy(_MEMO_DOC, tmp_path / "memo.md")

    report = _check(tmp_path, "memo.md")

    assert report["not_checked"] == {"layout": NO_OFFICE_PROGRAM} and "pages" not in report


@pytest.mark.real_libreoffice
def test_the_one_page_memo_doc_is_one_page_in_libreoffice(tmp_path: Path) -> None:
    from tests.libreoffice_probe import libreoffice_works

    if not libreoffice_works():
        pytest.skip("LibreOffice not usable here")
    shutil.copy(_MEMO_DOC, tmp_path / "memo.md")

    report = _check(tmp_path, "memo.md")

    assert report["checked"] == ["layout"] and report["pages"] == 1


# A Doc of every kind of block that fills its Word page: one more line takes a second page.
_FULL_PAGE_DOC = Path(__file__).parent / "fixtures" / "full-page-doc.md"


@pytest.mark.real_libreoffice
def test_the_full_page_doc_fills_exactly_one_page_in_libreoffice(tmp_path: Path) -> None:
    # The desktop app's PDF must print this Doc on one page too (doc-editor.spec.ts), so a count of
    # one from CheckDocument holds even for a Doc that fills its page.
    from tests.libreoffice_probe import libreoffice_works

    if not libreoffice_works():
        pytest.skip("LibreOffice not usable here")
    source = _FULL_PAGE_DOC.read_text(encoding="utf-8")
    (tmp_path / "full.md").write_text(source, encoding="utf-8")
    (tmp_path / "over.md").write_text(source + "One more line.\n", encoding="utf-8")

    assert _check(tmp_path, "full.md")["pages"] == 1
    assert _check(tmp_path, "over.md")["pages"] == 2


@pytest.mark.parametrize(
    ("extra", "lost"),
    [
        ("![The site plan](memo.doc/assets/plan.png)", "pictures"),
        ("```\nline one\nline two\n```", "code blocks"),
        ("<div>raw</div>", "HTML"),
        ("[site]: https://example.com/site", "lines the export leaves out"),
        ("> Quoted:\n>\n> ```\n> line one\n> line two\n> ```", "code blocks"),
        ("- Item:\n\n  ```\n  line one\n  line two\n  ```", "code blocks"),
        ("To: Dana  \nFrom: Lee", "line breaks inside a paragraph"),
        ("To: Dana\\\nFrom: Lee", "line breaks inside a paragraph"),
    ],
)
def test_a_doc_the_export_lays_out_differently_is_not_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: str, lost: str
) -> None:
    memo = _MEMO_DOC.read_text(encoding="utf-8")
    (tmp_path / "memo.md").write_text(f"{memo}\n{extra}\n", encoding="utf-8")
    monkeypatch.setattr(_check_document, "lay_out_as_pdf", lambda *_: pytest.fail("laid out"))

    report = _check(tmp_path, "memo.md")

    assert report["checked"] == [] and "pages" not in report
    assert report["not_checked"]["layout"].startswith(f"the Doc has {lost}, ")


@pytest.mark.parametrize(
    "extra",
    [
        "Appendix\n========",
        "Details\n-------",
        "#### Fine print",
        "###### Small print",
        "> ## Section",
        "- Parent\n  - #### Detail",
        "- One\n  - Two\n- Three\n  1. Four",
        "> One\n>> Two",
        "- One\n\n  > Two",
        "- One\n  - Two\n    - Three",
        "1. One\n   - Two\n     1. Three",
        "> One\n>> Two\n>>> Three",
        "- One\n\n  > Two\n  >\n  > - Three",
    ],
)
def test_doc_headings_and_nested_blocks_are_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: str
) -> None:
    memo = _MEMO_DOC.read_text(encoding="utf-8")
    (tmp_path / "memo.md").write_text(f"{memo}\n{extra}\n", encoding="utf-8")

    def office(file_path: Path, pdf_path: Path, state_dir: Path | None) -> str:
        _pdf(pdf_path, [_FULL])
        return "Word"

    monkeypatch.setattr(_check_document, "lay_out_as_pdf", office)
    report = _check(tmp_path, "memo.md")
    assert report["checked"] == ["layout"] and report["pages"] == 1
