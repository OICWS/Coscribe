"""Grep searches every format and keeps each file's own unit of navigation."""

from pathlib import Path

import pytest

from coscribe.tools import build_file_tools


def _search(root: Path, *allowed: Path):
    return next(
        tool
        for tool in build_file_tools(root, extra_readable=allowed)
        if tool.__name__ == "Grep"
    )


def test_search_reports_locations_across_office_formats(tmp_path: Path) -> None:
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation
    from reportlab.pdfgen.canvas import Canvas

    doc = Document()
    doc.add_paragraph("Terms")
    doc.add_paragraph("Automatic Renewal")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "renewal date"
    doc.save(tmp_path / "agreement.docx")

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "报价"
    sheet["B4"] = "Automatic renewal"
    workbook.save(tmp_path / "pricing.xlsx")

    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    slide.shapes.title.text = "Automatic renewal"
    deck.save(tmp_path / "summary.pptx")

    pdf = Canvas(str(tmp_path / "appendix.pdf"))
    pdf.drawString(72, 600, "Terms")
    pdf.showPage()
    pdf.drawString(72, 600, "Automatic renewal")
    pdf.save()
    (tmp_path / "broken.docx").write_bytes(b"bad document")

    result = _search(tmp_path)(query="RENEWAL", ignore_case=True)
    assert result["skipped"] == ["broken.docx"]
    assert result["truncated"] is False
    assert [
        {key: value for key, value in match.items() if key != "text"} for match in result["matches"]
    ] == [
        {"path": "agreement.docx", "paragraph": 2},
        {"path": "agreement.docx", "table": 1, "row": 1, "column": 1},
        {"path": "appendix.pdf", "page": 2},
        {"path": "pricing.xlsx", "sheet": "报价", "cell": "B4"},
        {"path": "summary.pptx", "slide": 2},
    ]


def test_search_keeps_extra_folder_paths_and_refuses_outside_workspace(tmp_path: Path) -> None:
    from docx import Document

    root = tmp_path / "workspace"
    shared = tmp_path / "shared"
    shared.mkdir()
    path = shared / "supplier.docx"
    doc = Document()
    doc.add_paragraph("自动续约")
    doc.save(path)
    search = _search(root, shared)
    assert search(query="续约", path=str(shared))["matches"][0]["path"] == str(path.resolve())
    with pytest.raises(PermissionError):
        _search(root)(query="续约", path=str(shared))
    assert search(query="续约", path=str(shared), pattern="*other*")["matches"] == []


def _write_pdf(path: Path, *pages: str) -> None:
    from reportlab.pdfgen.canvas import Canvas

    pdf = Canvas(str(path))
    for text in pages:
        for number, line in enumerate(text.split("\n")):
            pdf.drawString(72, 700 - 20 * number, line)
        pdf.showPage()
    pdf.save()


def test_a_pdf_match_is_its_line_with_the_page(tmp_path: Path) -> None:
    _write_pdf(tmp_path / "a.pdf", "code E-0097 here", "intro\ncode E-12 and E-0194")
    _write_pdf(tmp_path / "b.pdf", "code E-0001 elsewhere")
    grep = _search(tmp_path)

    found = grep(query=r"E-\d{4}\b", path="a.pdf", regex=True)["matches"]

    assert [(m["page"], m["text"]) for m in found] == [
        (1, "code E-0097 here"),
        (2, "code E-12 and E-0194"),
    ]
    assert grep(query=r"E-\d{4}\b", path="a.pdf")["matches"] == []
    with pytest.raises(ValueError, match="Invalid regex"):
        grep(query="(unclosed", regex=True)
    with pytest.raises(PermissionError):
        grep(query="x", path="../outside")


def test_the_output_modes_context_and_paging(tmp_path: Path) -> None:
    from docx import Document

    (tmp_path / "notes.txt").write_text("alpha\nrenewal one\nbeta\nrenewal two\n", "utf-8")
    doc = Document()
    for text in ("Terms", "Renewal is automatic", "Notice"):
        doc.add_paragraph(text)
    doc.save(tmp_path / "terms.docx")
    grep = _search(tmp_path)

    assert grep(query="enewal", output_mode="files_with_matches")["files"] == [
        "notes.txt",
        "terms.docx",
    ]
    assert grep(query="enewal", output_mode="count")["counts"] == [
        {"path": "notes.txt", "count": 2},
        {"path": "terms.docx", "count": 1},
    ]
    [shown] = grep(query="Renewal", pattern="*.docx", context=1)["matches"]
    assert shown == {
        "path": "terms.docx",
        "paragraph": 2,
        "text": "Renewal is automatic",
        "before": ["Terms"],
        "after": ["Notice"],
    }
    first = grep(query="renewal", head_limit=1)
    rest = grep(query="renewal", head_limit=1, offset=1)
    assert [m["line"] for m in first["matches"]] == [2] and first["truncated"]
    assert [m["line"] for m in rest["matches"]] == [4] and not rest["truncated"]
    with pytest.raises(ValueError, match="output_mode"):
        grep(query="x", output_mode="lines")


def test_the_merged_search_tools_run_grep_with_their_arguments(tmp_path: Path) -> None:
    from coscribe.tool_titles import current_tool_name

    _write_pdf(tmp_path / "a.pdf", "Error code 7")
    grep = _search(tmp_path)

    for old in ("SearchPdf", "search_pdf", "SearchDocuments", "search_documents"):
        assert current_tool_name(old) == "Grep"
    found = grep(query="Error code", path=".", pattern="*.pdf", regex=False)["matches"]
    assert [(m["path"], m["page"]) for m in found] == [("a.pdf", 1)]


def test_what_a_limit_leaves_unsearched_is_said_not_paged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docx import Document

    from coscribe.tools import _office_search

    monkeypatch.setattr(_office_search, "_MAX_FILES", 2)
    monkeypatch.setattr(_office_search, "_MAX_PDF_PAGES", 1)
    for name in ("a", "b", "c"):
        doc = Document()
        doc.add_paragraph("renewal")
        doc.save(tmp_path / f"{name}.docx")
    _write_pdf(tmp_path / "long.pdf", "renewal one", "renewal two")
    grep = _search(tmp_path)

    first = grep(query="renewal", pattern="*.docx", head_limit=1)
    rest = grep(query="renewal", pattern="*.docx", head_limit=1, offset=1)
    assert first["truncated"] and not rest["truncated"]
    assert "not_searched" not in first
    assert rest["files_searched"] == 2 and rest["not_searched"].startswith("c.docx")
    pdf = grep(query="renewal", path="long.pdf")
    assert [m["page"] for m in pdf["matches"]] == [1]
    assert pdf["partly_searched"] == ["long.pdf"]
