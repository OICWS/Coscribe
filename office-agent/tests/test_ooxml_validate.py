from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from coscribe_ooxml import (
    assert_ooxml_valid,
    assert_wml_valid,
    new_ooxml_errors,
    ooxml_errors,
)
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from .openxml import tools_of

_P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_P14_NS = "http://schemas.microsoft.com/office/powerpoint/2010/main"

_NSMAP = {"p": _P_NS, "a": _A_NS, "r": _R_NS}


def _bare_slide() -> object:
    """A minimal, schema-correct <p:sld> -- same shape python-pptx's own
    `add_slide` produces (cSld/spTree/nvGrpSpPr with the mandatory
    id/name/cNvGrpSpPr/nvPr, then an empty grpSpPr)."""
    sld = etree.Element(f"{{{_P_NS}}}sld", nsmap=_NSMAP)
    c_sld = etree.SubElement(sld, f"{{{_P_NS}}}cSld")
    sp_tree = etree.SubElement(c_sld, f"{{{_P_NS}}}spTree")
    nv_grp = etree.SubElement(sp_tree, f"{{{_P_NS}}}nvGrpSpPr")
    etree.SubElement(nv_grp, f"{{{_P_NS}}}cNvPr", id="1", name="")
    etree.SubElement(nv_grp, f"{{{_P_NS}}}cNvGrpSpPr")
    etree.SubElement(nv_grp, f"{{{_P_NS}}}nvPr")
    etree.SubElement(sp_tree, f"{{{_P_NS}}}grpSpPr")
    return sld


def test_valid_real_pptx_slide_passes(tmp_path: Path) -> None:
    from pptx import Presentation

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Hello"
    prs.save(tmp_path / "deck.pptx")

    reopened = Presentation(tmp_path / "deck.pptx")
    assert ooxml_errors(reopened.slides[0].element) == []
    assert_ooxml_valid(reopened.slides[0].element, "test")  # must not raise


def test_theme_root_validates_against_the_same_schema() -> None:
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    prs = Presentation()
    theme_part = prs.slide_masters[0].part.part_related_by(RT.THEME)
    theme_root = etree.fromstring(theme_part.blob)

    assert ooxml_errors(theme_root) == []


def test_wrong_child_order_is_rejected() -> None:
    # ECMA-376's CT_Slide requires <p:transition> after <p:cSld>, never
    # before it -- a real defect this validator exists to catch.
    sld = _bare_slide()
    transition = etree.Element(f"{{{_P_NS}}}transition")
    sld.insert(0, transition)

    errors = ooxml_errors(sld)
    assert errors != []
    assert any("transition" in error for error in errors)


def test_assert_ooxml_valid_raises_with_context_and_leaves_no_side_effect() -> None:
    sld = _bare_slide()
    sld.insert(0, etree.Element(f"{{{_P_NS}}}transition"))

    try:
        assert_ooxml_valid(sld, "my_tool")
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "my_tool" in str(exc)
        assert "not modified" in str(exc)


def test_extension_attribute_without_mc_ignorable_is_rejected() -> None:
    # The false-positive this module exists to avoid also has a real
    # negative case: an extension attribute with NO matching mc:Ignorable
    # declaration anywhere is a genuine defect, not something to wave
    # through just because it's in a foreign namespace.
    sld = _bare_slide()
    transition = etree.SubElement(sld, f"{{{_P_NS}}}transition", nsmap={"p14": _P14_NS})
    transition.set(f"{{{_P14_NS}}}dur", "800")
    etree.SubElement(transition, f"{{{_P_NS}}}fade")

    errors = ooxml_errors(sld)
    assert errors != []


def test_extension_attribute_with_mc_ignorable_is_accepted() -> None:
    # Same document as above, but with the mc:Ignorable declaration real
    # PowerPoint-authored files carry alongside p14: content -- this is
    # exactly what _set_slide_transition/_mark_mce_ignorable produce.
    sld = _bare_slide()
    transition = etree.SubElement(sld, f"{{{_P_NS}}}transition", nsmap={"p14": _P14_NS})
    transition.set(f"{{{_P14_NS}}}dur", "800")
    etree.SubElement(transition, f"{{{_P_NS}}}fade")
    sld.set(f"{{{_MC_NS}}}Ignorable", "p14")

    assert ooxml_errors(sld) == []
    # The real element passed in must be untouched -- validation works on
    # a stripped copy, never mutates the caller's own tree.
    assert sld.get(f"{{{_MC_NS}}}Ignorable") == "p14"
    assert transition.get(f"{{{_P14_NS}}}dur") == "800"


def test_unrelated_ignorable_namespace_does_not_hide_a_real_defect() -> None:
    # mc:Ignorable="p14" must only excuse p14: content -- a genuine
    # out-of-order core element right next to it should still fail.
    sld = _bare_slide()
    sld.set(f"{{{_MC_NS}}}Ignorable", "p14")
    bogus = etree.Element(f"{{{_P_NS}}}transition")
    sld.insert(0, bogus)

    errors = ooxml_errors(sld)
    assert errors != []


def test_valid_real_docx_document_passes_wml_validation(tmp_path: Path) -> None:
    # Exercises every WriteDocument block kind in one document: headings,
    # bullets, numbers, a table, a TOC field, and a {{comment: ...}}
    # anchor -- the full real surface `WriteDocument` produces.
    from coscribe.tools.office.document_tools import DocumentToolkit

    toolkit = DocumentToolkit(tmp_path)
    content = (
        "# Title\n\n## Subheading\n\nA plain paragraph with **bold** text.\n\n"
        "- bullet one\n- bullet two\n\n1. number one\n2. number two\n\n"
        "[TOC]\n\n| a | b |\n| - | - |\n| 1 | 2 |\n\n"
        "Last paragraph.{{comment: a note}}\n"
    )
    toolkit.write_docx("out.docx", content)  # must not raise

    from docx import Document

    reopened = Document(str(tmp_path / "out.docx"))
    assert ooxml_errors(reopened.element, schema_path=_wml_xsd()) == []
    assert_wml_valid(reopened.element, "test")  # must not raise


def test_valid_real_docx_with_track_changes_passes_wml_validation(tmp_path: Path) -> None:
    # <w:ins>/<w:del> tracked-insertion markup (_mark_paragraph_inserted)
    # is hand-built XML, exactly the class of write this gate exists for.
    from coscribe.tools.office.document_tools import DocumentToolkit

    toolkit = DocumentToolkit(tmp_path)
    toolkit.write_docx(
        "tracked.docx",
        "# Heading\n\nA new paragraph.",
        track_changes=True,
        change_author="Reviewer",
    )

    from docx import Document

    reopened = Document(str(tmp_path / "tracked.docx"))
    assert ooxml_errors(reopened.element, schema_path=_wml_xsd()) == []


def test_valid_real_docx_from_template_with_track_changes_passes_wml_validation(
    tmp_path: Path,
) -> None:
    # _mark_body_deleted's <w:del> paragraph-mark-deletion markup on a
    # template's existing content, exercised together with a new
    # tracked-insertion paragraph.
    from coscribe.tools.office.document_tools import DocumentToolkit

    toolkit = DocumentToolkit(tmp_path)
    toolkit.write_docx("template.docx", "# Old Report\n\nOld paragraph content.")
    toolkit.write_docx(
        "redlined.docx",
        "# New Heading\n\nNew paragraph body.",
        template_path="template.docx",
        track_changes=True,
    )

    from docx import Document

    reopened = Document(str(tmp_path / "redlined.docx"))
    assert ooxml_errors(reopened.element, schema_path=_wml_xsd()) == []


def test_docx_element_in_wrong_position_is_rejected() -> None:
    # A <w:sectPr> (section properties) directly inside a run is
    # schema-illegal -- a real defect this gate exists to catch, the wml
    # analogue of the pml "wrong transition order" test above.
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    document = Document()
    document.add_paragraph("hello")
    paragraph = document.element.body.find(qn("w:p"))
    run = paragraph.find(qn("w:r"))
    run.append(OxmlElement("w:sectPr"))

    errors = ooxml_errors(document.element, schema_path=_wml_xsd())
    assert errors != []
    assert any("sectPr" in error for error in errors)


def test_assert_wml_valid_raises_with_context_and_leaves_no_side_effect() -> None:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    document = Document()
    document.add_paragraph("hello")
    paragraph = document.element.body.find(qn("w:p"))
    run = paragraph.find(qn("w:r"))
    run.append(OxmlElement("w:sectPr"))

    try:
        assert_wml_valid(document.element, "WriteDocument")
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "WriteDocument" in str(exc)
        assert "not modified" in str(exc)


def _wml_xsd() -> Path:
    from coscribe_ooxml import WORD_SCHEMA

    return WORD_SCHEMA


def _faulty_document() -> Any:
    """A border colour of eight digits, as some programs write it and Word opens it."""
    from docx import Document
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    document = Document()
    for text in ("The budget is due in May.", "Travel is booked in June."):
        properties = document.add_paragraph(text)._p.get_or_add_pPr()
        border = '<w:top w:val="single" w:sz="4" w:color="FF000000"/>'
        properties.append(parse_xml(f"<w:pBdr {nsdecls('w')}>{border}</w:pBdr>"))
    return document


def test_a_fault_the_part_had_before_is_not_new_and_a_copy_of_it_is_not_either() -> None:
    before = _faulty_document().element
    after = deepcopy(before)
    body = after.body
    body.insert(0, deepcopy(body[0]))

    assert ooxml_errors(after, schema_path=_wml_xsd())
    assert new_ooxml_errors(after, before, _wml_xsd()) == []
    assert_wml_valid(after, "test", before=lambda: before)


def test_only_the_fault_an_edit_brings_in_is_named() -> None:
    before = _faulty_document().element
    after = deepcopy(before)
    after.body[1].pPr.append(OxmlElement("w:sectPrChange"))

    with pytest.raises(RuntimeError, match="sectPrChange") as refused:
        assert_wml_valid(after, "test", before=lambda: before)
    assert "FF000000" not in str(refused.value)


def test_a_known_kind_of_fault_in_a_new_place_is_new() -> None:
    before = _faulty_document().element
    before.body[0].find(qn("w:r")).append(OxmlElement("w:sectPr"))
    after = deepcopy(before)
    after.body[1].append(OxmlElement("w:sectPr"))
    after.body[1].append(OxmlElement("w:sectPr"))

    assert len(new_ooxml_errors(after, before, _wml_xsd())) == 1


def _colour(value: str) -> Any:
    colour = OxmlElement("w:color")
    colour.set(qn("w:val"), value)
    return colour


def test_an_old_fault_that_goes_does_not_excuse_a_new_one_elsewhere() -> None:
    from docx import Document

    document = Document()
    old, new = document.add_paragraph().add_run("Old"), document.add_paragraph().add_run("New")
    new.bold = True
    old._r.get_or_add_rPr().append(_colour("FF121212"))
    before = deepcopy(document.element)
    old._r.rPr[0].set(qn("w:val"), "336699")
    new._r.rPr.append(_colour("FF121212"))

    assert len(new_ooxml_errors(document.element, before, _wml_xsd())) == 1


def test_an_old_fault_stays_old_when_something_goes_in_before_it() -> None:
    from docx import Document

    document = Document()
    run = document.add_paragraph().add_run("Old")
    run._r.get_or_add_rPr().append(_colour("FF121212"))
    before = deepcopy(document.element)
    run.bold = True

    assert new_ooxml_errors(document.element, before, _wml_xsd()) == []


def test_an_old_fault_of_a_shape_does_not_excuse_one_of_another_kind() -> None:
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls

    stop = "<a:gs pos='{}'><a:srgbClr val='{}'/></a:gs>"
    shape = (
        f"<p:sld {nsdecls('p', 'a')}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id='1' name=''/>"
        "<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id='2' "
        "name='Box'/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{}</p:spPr></p:sp></p:spTree>"
        "</p:cSld></p:sld>"
    )
    solid = "<a:solidFill><a:srgbClr val='FF000000'/></a:solidFill>"
    stops = stop.format(0, "FF000000") + stop.format(100000, "000000")
    before = parse_xml(shape.format(solid))
    after = parse_xml(shape.format(f"<a:gradFill><a:gsLst>{stops}</a:gsLst></a:gradFill>"))

    assert new_ooxml_errors(before, before) == []
    assert len(new_ooxml_errors(after, before)) == 1


def test_a_word_file_with_a_fault_of_its_own_takes_edits(tmp_path: Path) -> None:
    replace, review = (
        tools_of(tmp_path)[name] for name in ("ReplaceDocumentText", "EditDocumentReview")
    )
    path = tmp_path / "budget.docx"
    for tracked in (False, True):
        _faulty_document().save(str(path))
        replace("budget.docx", "May", "April", track_changes=tracked)
    review("budget.docx", [{"op": "accept_all"}])

    from docx import Document

    document = Document(str(path))
    assert [p.text for p in document.paragraphs][0] == "The budget is due in April."
    assert document.element.xml.count('w:color="FF000000"') == 2


def test_a_deck_with_faults_of_its_own_takes_edits_and_no_new_fault(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls

    fill = f"<a:solidFill {nsdecls('a')}><a:srgbClr val='FF000000'/></a:solidFill>"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Budget"
    slide.shapes.title._element.spPr.append(parse_xml(fill))
    theme = deck.slide_master.part.part_related_by(RT.THEME)
    theme._blob = theme.blob.replace(b'<a:srgbClr val="8064A2"/>', b'<a:srgbClr val="FF8064A2"/>')
    assert b"FF8064A2" in theme.blob
    deck.save(str(tmp_path / "budget.pptx"))
    tools = tools_of(tmp_path)

    tools["SetTransition"]("budget.pptx", 1, "fade")
    tools["EditThemeColors"]("budget.pptx", "accent1=112233")
    written = (tmp_path / "budget.pptx").read_bytes()
    with pytest.raises(RuntimeError, match="nonsense") as refused:
        tools["EditSlideXml"]("budget.pptx", 1, "0", "//a:srgbClr", set_attributes="val=nonsense")
    assert "FF000000" not in str(refused.value)
    assert (tmp_path / "budget.pptx").read_bytes() == written
