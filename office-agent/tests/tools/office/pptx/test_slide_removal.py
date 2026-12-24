"""A slide that is taken out leaves the file, whatever on the other slides still named it."""

import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from coscribe_ooxml import assert_ooxml_valid
from coscribe_pptx.slide_removal import remove_slides
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.util import Inches

from .helpers import _tools_by_name

_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
_SECRET = "Cancelled shipment"


def _deck(path: Path, count: int = 3) -> Any:
    """Slide 2 holds the words that have to go."""
    prs = Presentation()
    for i in range(count):
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = _SECRET if i == 1 else f"Page {i + 1}"
        slide.notes_slide.notes_text_frame.text = _SECRET if i == 1 else "note"
    prs.save(path)
    return Presentation(path)


def _button(slide: Any, target: Any) -> Any:
    shape = slide.shapes.add_textbox(Inches(1), Inches(3), Inches(2), Inches(1))
    shape.text_frame.text = "Open"
    shape.click_action.target_slide = target
    return shape


def _show(prs: Any, *numbers: int) -> None:
    ids = [entry.rId for entry in prs.part._element.sldIdLst]
    slides = "".join(f'<p:sld r:id="{ids[n - 1]}"/>' for n in numbers)
    prs.part._element.find(f"{{{_P}}}notesSz").addnext(
        parse_xml(
            f'<p:custShowLst xmlns:p="{_P}" xmlns:r="{_R}"><p:custShow name="Training" id="0">'
            f"<p:sldLst>{slides}</p:sldLst></p:custShow></p:custShowLst>"
        )
    )


def _sections(prs: Any) -> None:
    ids = "".join(f'<p14:sldId id="{e.id}"/>' for e in prs.part._element.sldIdLst)
    prs.part._element.append(
        parse_xml(
            f'<p:extLst xmlns:p="{_P}"><p:ext uri="{{521415D9-36F7-43E2-AB2F-B90AF26B5E84}}">'
            f'<p14:sectionLst xmlns:p14="{_P14}"><p14:section name="All" '
            f'id="{{6F0A1C1E-1111-4C4C-9A9A-0123456789AB}}"><p14:sldIdLst>{ids}</p14:sldIdLst>'
            "</p14:section></p14:sectionLst></p:ext></p:extLst>"
        )
    )


def _titles_listed(prs: Any) -> None:
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI

    package = prs.part.package
    ns = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
    vt = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
    blob = (
        f'<Properties xmlns="{ns}" xmlns:vt="{vt}"><TitlesOfParts><vt:vector size="1" '
        f'baseType="lpstr"><vt:lpstr>{_SECRET}</vt:lpstr></vt:vector></TitlesOfParts>'
        "<Company>Acme</Company></Properties>"
    ).encode()
    kind = "application/vnd.openxmlformats-officedocument.extended-properties+xml"
    for rid, rel in list(package._rels.items()):
        if rel.reltype == RT.EXTENDED_PROPERTIES:
            package._rels.pop(rid)
    package.relate_to(
        Part(PackURI("/docProps/app.xml"), kind, package, blob), RT.EXTENDED_PROPERTIES
    )


def _everything(path: Path) -> bytes:
    with zipfile.ZipFile(path) as package:
        assert len(package.namelist()) == len(set(package.namelist()))
        return b"\n".join(package.read(name) for name in package.namelist())


def _named(path: Path) -> list[str]:
    root = Presentation(path).part._element
    return [entry.get("id") for entry in root.iter(f"{{{_P14}}}sldId")]


def test_a_deleted_slide_leaves_with_every_link_to_it(tmp_path: Path) -> None:
    path = tmp_path / "deck.pptx"
    prs = _deck(path)
    first, second, third = prs.slides
    gone = _button(first, second)
    stays = _button(first, third)
    run = first.shapes.title.text_frame.paragraphs[0].runs[0]
    rid = first.part.relate_to(second.part, RT.SLIDE)
    run.hyperlink.address = "https://example.com"
    link = run._r.rPr.hlinkClick
    link.set(f"{{{_R}}}id", rid)
    link.set("action", "ppaction://hlinksldjump")
    _show(prs, 1, 2)
    _sections(prs)
    _titles_listed(prs)
    prs.save(path)

    result = _tools_by_name(tmp_path)["DeleteSlide"](path="deck.pptx", slide=2)

    assert result["receipt"]["collateral"] == []
    after = Presentation(path)
    first, last = after.slides
    shapes = {shape.shape_id: shape for shape in first.shapes}
    assert shapes[gone.shape_id].text_frame.text == "Open"
    assert shapes[gone.shape_id].click_action.target_slide is None
    assert shapes[stays.shape_id].click_action.target_slide.slide_id == last.slide_id
    assert first.shapes.title.text == "Page 1"
    assert first.shapes.title.text_frame.paragraphs[0].runs[0]._r.rPr.hlinkClick is None
    assert _SECRET.encode() not in _everything(path) and b"Acme" in _everything(path)
    shows = after.part._element.findall(f".//{{{_P}}}custShow/{{{_P}}}sldLst/{{{_P}}}sld")
    assert len(shows) == 1
    assert _named(path) == [str(s.slide_id) for s in after.slides]
    for slide in after.slides:
        assert_ooxml_valid(slide._element, "slide")
    assert_ooxml_valid(after.part._element, "presentation")
    # The deck can be read again: a dead link stopped this.
    _tools_by_name(tmp_path)["ListShapes"](path="deck.pptx", slide=1)


def test_a_show_left_empty_goes_with_what_opens_it(tmp_path: Path) -> None:
    prs = _deck(tmp_path / "deck.pptx")
    _show(prs, 2)
    button = _button(prs.slides[0], prs.slides[2])
    link = button._element.nvSpPr.cNvPr.find("{*}hlinkClick")
    link.set("action", "ppaction://customshow?id=0&return=true")
    link.set(f"{{{_R}}}id", "")
    # python-pptx keeps a diagram's data only as bytes.
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI

    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    kind = "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml"
    data = (
        f'<d xmlns:a="{a}"><a:hlinkClick action="ppaction://customshow?id=0"/>'
        '<a:hlinkClick action="ppaction://customshow?id=1"/></d>'
    ).encode()
    diagram = Part(PackURI("/ppt/diagrams/data1.xml"), kind, prs.part.package, data)
    prs.slides[0].part.relate_to(diagram, RT.DIAGRAM_DATA)
    remove_slides(prs, [1])
    assert b"id=0" not in diagram.blob and b"id=1" in diagram.blob
    out = BytesIO()
    prs.save(out)
    after = Presentation(out)
    assert after.part._element.find(f"{{{_P}}}custShowLst") is None
    assert b"customshow" not in etree.tostring(after.slides[0]._element)


def test_a_zoom_of_the_slide_is_refused_and_nothing_changes(tmp_path: Path) -> None:
    path = tmp_path / "deck.pptx"
    prs = _deck(path)
    zoom = etree.SubElement(prs.slides[0].shapes._spTree, "{urn:test}sldZmObj")
    zoom.set("sldId", str(prs.slides[1].slide_id))
    before = etree.tostring(prs.part._element)
    with pytest.raises(ValueError, match="zoom"):
        remove_slides(prs, [1])
    assert etree.tostring(prs.part._element) == before and len(prs.slides) == 3


@pytest.mark.parametrize("linked", ["show", "layout", "nothing"])
def test_a_new_deck_holds_nothing_of_the_templates_slides(tmp_path: Path, linked: str) -> None:
    path = tmp_path / "template.pptx"
    prs = _deck(path)
    if linked == "show":
        _show(prs, 2)
    elif linked == "layout":
        layout = prs.slide_layouts[5]
        rid = layout.part.relate_to(prs.slides[1].part, RT.SLIDE)
        name = layout.placeholders[0]._element.nvSpPr.cNvPr
        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        name.append(
            parse_xml(
                f'<a:hlinkClick xmlns:a="{a}" xmlns:r="{_R}" r:id="{rid}" '
                'action="ppaction://hlinksldjump"/>'
            )
        )
    _titles_listed(prs)
    prs.save(path)
    source = path.read_bytes()

    _tools_by_name(tmp_path)["WritePresentation"](
        path="new.pptx", content="# Current\n- text", template_path="template.pptx"
    )

    assert _SECRET.encode() not in _everything(tmp_path / "new.pptx")
    with zipfile.ZipFile(tmp_path / "new.pptx") as package:
        names = package.namelist()
    assert [n for n in names if n.startswith("ppt/slides/slide")] == ["ppt/slides/slide1.xml"]
    assert not [n for n in names if "thumbnail" in n]
    assert path.read_bytes() == source


def test_a_filled_template_drops_the_slides_it_has_no_text_for(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.template_slides import adjust_template_content_slides

    prs = _deck(tmp_path / "template.pptx", 4)
    # Slide 2 stays, slide 3 goes: the button on slide 1 opened slide 3.
    prs.slides[2].shapes.title.text = "Retired sample"
    _button(prs.slides[0], prs.slides[2])
    roles = adjust_template_content_slides(prs, ["title", "content", "content", "closing"], 3)
    prs.save(tmp_path / "out.pptx")
    assert roles == ["title", "content", "closing"]
    assert b"Retired sample" not in _everything(tmp_path / "out.pptx")
