"""Changing paper size must keep each native Word section's orientation."""

from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION_START
from docx.shared import Inches

from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.docx._xml import _apply_page_setup


def _two_sections():
    doc = Document()
    cover = doc.sections[0]
    cover.page_width, cover.page_height = Inches(8.5), Inches(11)
    cover.header.paragraphs[0].text = "Cover letterhead"
    doc.add_paragraph("Summary of returns")
    annex = doc.add_section(WD_SECTION_START.NEW_PAGE)
    annex.orientation = WD_ORIENT.LANDSCAPE
    annex.page_width, annex.page_height = Inches(14), Inches(8.5)
    annex.left_margin = Inches(1.25)
    annex.header.is_linked_to_previous = False
    annex.header.paragraphs[0].text = "Wide annex"
    doc.add_paragraph("Regional return counts")
    return doc


def _paper(section):
    return section.page_width.twips, section.page_height.twips, section.orientation


P, L = WD_ORIENT.PORTRAIT, WD_ORIENT.LANDSCAPE
LETTER_P, LETTER_L = (12240, 15840, P), (15840, 12240, L)
A4_P, A4_L = (11906, 16838, P), (16838, 11906, L)
LEGAL_P, LEGAL_L = (12240, 20160, P), (20160, 12240, L)


@pytest.mark.parametrize(
    ("paper", "orientation", "expected"),
    [
        ("a4", "", [A4_P, A4_L]),
        ("letter", "", [LETTER_P, LETTER_L]),
        ("legal", "", [LEGAL_P, LEGAL_L]),
        ("a4", "landscape", [A4_L, A4_L]),
        ("letter", "portrait", [LETTER_P, LETTER_P]),
        ("", "landscape", [LETTER_L, LEGAL_L]),
        ("", "portrait", [LETTER_P, LEGAL_P]),
        ("", "", [LETTER_P, LEGAL_L]),
    ],
)
def test_paper_change_respects_each_section(paper, orientation, expected):
    doc = _two_sections()
    headers = [s.header.paragraphs[0].text for s in doc.sections]
    margins = [s.left_margin for s in doc.sections]
    paragraphs = [p.text for p in doc.paragraphs]
    _apply_page_setup(doc, paper, orientation)
    out = BytesIO()
    doc.save(out)
    saved = Document(out)
    assert [_paper(s) for s in saved.sections] == expected
    assert [s.header.paragraphs[0].text for s in saved.sections] == headers
    assert [s.left_margin for s in saved.sections] == margins
    assert [p.text for p in saved.paragraphs] == paragraphs


def test_write_document_inherits_landscape_from_template(tmp_path: Path):
    template = tmp_path / "route.docx"
    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Inches(14), Inches(8.5)
    section.header.paragraphs[0].text = "Route manifest"
    doc.add_paragraph("Last week's route")
    doc.save(template)
    original = template.read_bytes()
    tools = {t.__name__: t for t in build_document_tools(tmp_path)}  # type: ignore[attr-defined]
    tools["WriteDocument"](
        path="new.docx", content="This week's route", template_path=template.name, page_size="a4"
    )
    saved = Document(tmp_path / "new.docx")
    assert _paper(saved.sections[0]) == A4_L
    assert saved.sections[0].header.paragraphs[0].text == "Route manifest"
    assert [p.text for p in saved.paragraphs] == ["This week's route"]
    assert template.read_bytes() == original
