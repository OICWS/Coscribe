"""Cross-format search keeps the original file's unit of navigation."""

from pathlib import Path

import pytest

from coscribe.tools import build_file_tools


def _search(root: Path, *allowed: Path):
    return next(
        tool
        for tool in build_file_tools(root, extra_readable=allowed)
        if tool.__name__ == "search_documents"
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

    result = _search(tmp_path)(query="RENEWAL")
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
