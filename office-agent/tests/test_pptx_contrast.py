"""CheckDocument must inspect the paint under the letters in a wide text frame."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from tests.test_check_document import _check


def _controls(path: Path) -> None:
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(40 / 3), Inches(7.5)
    dark = RGBColor.from_string("12304E")
    white = RGBColor.from_string("FFFFFF")
    for number, rect in enumerate(((0.78, 3.8), (0.78, 9), None, (3.9, 3), None), 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = white
        if rect:
            x, width = rect
            shape = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(x), Inches(1.7), Inches(width), Inches(1.6)
            )
            shape.fill.solid()
            shape.fill.fore_color.rgb = dark
            shape.line.fill.background()
        box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1.3))
        if number == 5:
            box.fill.solid()
            box.fill.fore_color.rgb = dark
        para = box.text_frame.paragraphs[0]
        para.alignment = PP_ALIGN.LEFT
        run = para.add_run()
        run.text = "Invisible left of fill" if number == 4 else "Visible sibling"
        run.font.name, run.font.size, run.font.color.rgb = "Liberation Sans", Pt(28), white
    deck.save(str(path))


def test_layout_controls(tmp_path: Path) -> None:
    path = tmp_path / "layout-controls.pptx"
    _controls(path)
    original = path.read_bytes()
    findings = _check(tmp_path, path.name)["findings"]
    assert path.read_bytes() == original
    assert [f["where"]["slide"] for f in findings if "cannot be read" in f["problem"]] == [3, 4]
    assert not any(
        f["where"].get("slide") in (1, 2, 5) and "contrast" in f["problem"] for f in findings
    )
    assert any(
        f["where"].get("slide") == 4 and "contrast unverified" in f["problem"] for f in findings
    )


def test_mixed_or_unknown_paint_has_no_invented_ratio(tmp_path: Path) -> None:
    path = tmp_path / "layout-controls.pptx"
    _controls(path)
    deck = Presentation(str(path))
    deck.slides[0].shapes[0].width = Inches(0.7)
    deck.slides[4].shapes[0].fill.gradient()
    deck.save(str(path))
    findings = _check(tmp_path, path.name)["findings"]
    for number in (1, 5):
        problems = [f["problem"] for f in findings if f["where"].get("slide") == number]
        assert any("contrast unverified" in problem for problem in problems)
        assert not any("cannot be read" in problem for problem in problems)


def test_check_document_distinguishes_text_from_intersecting_frames(tmp_path: Path) -> None:
    path = tmp_path / "layout-controls.pptx"
    _controls(path)
    deck = Presentation(str(path))
    # LibreOffice PDF span gaps for controls 6–8: +26.3, -26.2 and +141.5 pt.
    for offset in (0.8, 0.07, 2.4):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
        for y, label, colour in ((2, "ALPHA ROW", "000000"), (2 + offset, "BRAVO ROW", "800000")):
            box = slide.shapes.add_textbox(Inches(1), Inches(y), Inches(6), Inches(2))
            para = box.text_frame.paragraphs[0]
            para.alignment = PP_ALIGN.LEFT
            run = para.add_run()
            run.text = label
            run.font.name, run.font.size = "Liberation Sans", Pt(28)
            run.font.color.rgb = RGBColor.from_string(colour)
    deck.save(str(path))

    original = path.read_bytes()
    findings = _check(tmp_path, path.name)["findings"]
    assert path.read_bytes() == original
    pairs = [f for f in findings if "ALPHA ROW" in f["problem"] and "BRAVO ROW" in f["problem"]]
    assert [f["where"]["slide"] for f in pairs] == [7]
    assert pairs[0]["severity"] == "warning" and "may overlap" in pairs[0]["problem"]
    assert [f["where"]["slide"] for f in findings if "cannot be read" in f["problem"]] == [3, 4]


def test_enlarged_group_keeps_a_possible_collision(tmp_path: Path) -> None:
    path = tmp_path / "scaled-group.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    for y, label in ((1.0, "Alpha"), (1.3, "Bravo")):
        box = group.shapes.add_textbox(Inches(1), Inches(y), Inches(3), Inches(2))
        box.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
        run = box.text_frame.paragraphs[0].add_run()
        run.text, run.font.size = label, Pt(28)
    group.width = Inches(6)
    group.height = Inches(4.6)
    deck.save(str(path))

    findings = _check(tmp_path, path.name)["findings"]
    assert any("may overlap" in f["problem"] and f["severity"] == "warning" for f in findings)


def test_inherited_alignment_keeps_a_possible_collision(tmp_path: Path) -> None:
    from lxml.etree import SubElement

    path = tmp_path / "inherited-alignment.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    wide = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(2))
    narrow = slide.shapes.add_textbox(Inches(3.6), Inches(1), Inches(3), Inches(2))
    for box, label in ((wide, "Alpha"), (narrow, "Bravo")):
        run = box.text_frame.paragraphs[0].add_run()
        run.text, run.font.size = label, Pt(28)
    narrow.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    style = wide._element.xpath("./p:txBody/a:lstStyle")[0]
    SubElement(style, "{http://schemas.openxmlformats.org/drawingml/2006/main}lvl1pPr", algn="ctr")
    deck.save(str(path))

    findings = _check(tmp_path, path.name)["findings"]
    assert any("may overlap" in f["problem"] and f["severity"] == "warning" for f in findings)


def test_display_capitals_can_extend_past_estimated_lowercase_width(tmp_path: Path) -> None:
    path = tmp_path / "capitals.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for x in (1, 1 + 100 / 96):
        box = slide.shapes.add_textbox(Inches(x), Inches(1), Inches(4), Inches(2))
        para = box.text_frame.paragraphs[0]
        para.alignment = PP_ALIGN.LEFT
        run = para.add_run()
        run.text, run.font.size, run.font.name = "little", Pt(28), "Arial"
        run._r.get_or_add_rPr().set("cap", "all")
    deck.save(str(path))

    findings = _check(tmp_path, path.name)["findings"]
    assert any("may overlap" in f["problem"] and f["severity"] == "warning" for f in findings)
