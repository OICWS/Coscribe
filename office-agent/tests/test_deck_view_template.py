"""A slide of a deck built on the user's template, as the Slides panel draws it: the template's
background, master and layout shapes and what the page took over from a template slide lie under
the page, so the panel shows what PowerPoint shows."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Emu, Inches

from coscribe.tools.office.pptx import SectionError, save_slide, slide_parts, slide_svg
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_engine_template import _page, _template

_TABLE = (
    '<g id="risks" data-pptx-replace-with="table"><metadata type="application/json">'
    '{"x": 64, "y": 300, "width": 560, "height": 120, "schema": "ppt-master.semantic-table.v2",'
    ' "columns": ["风险", "负责人"], "rows": [["范围蔓延", "张明"]]}'
    "</metadata></g>"
)


def _build(tmp_path: Path, *pages: str) -> Path:
    folder = tmp_path / "pages"
    folder.mkdir()
    for i, page in enumerate(pages, start=1):
        (folder / f"{i:02d}.svg").write_text(page, encoding="utf-8")
    report = build_deck(folder, tmp_path / "deck.pptx", template=tmp_path / "t.pptx")
    assert report.ok, [e for p in report.pages for e in p.errors]
    return tmp_path / "deck.pptx"


def test_the_template_slides_decoration_lies_under_the_page(tmp_path: Path) -> None:
    _template(tmp_path / "t.pptx")
    deck = _build(tmp_path, _page('data-template-slide="1"'))

    svg = slide_svg(deck, 0, tmp_path)

    panel = svg.find('fill="#1E2761"')
    logo = svg.find("data:image/png;base64,")
    title = svg.find("第三季度汇报")
    assert 0 < panel < title
    assert 0 < logo < title


def test_the_masters_shapes_and_background_are_drawn(tmp_path: Path) -> None:
    _template(tmp_path / "t.pptx")
    prs = Presentation(str(tmp_path / "t.pptx"))
    master = prs.slide_masters[0]
    # python-pptx adds shapes to slides only: draw the stripe on a slide and move it.
    stripe = prs.slides[0].shapes.add_shape(1, Emu(12000000), 0, Emu(192000), prs.slide_height)
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = RGBColor(0x00, 0x8E, 0xCF)
    master.shapes._spTree.append(stripe.element)
    master.background.fill.solid()
    master.background.fill.fore_color.rgb = RGBColor(0xF4, 0xF4, 0xF4)
    prs.save(str(tmp_path / "t.pptx"))
    deck = _build(tmp_path, _page('data-layout="Blank"'))

    svg = slide_svg(deck, 0, tmp_path)

    assert re.search(r'<rect x="0" y="0" width="1280\.00" height="720\.00" fill="#F4F4F4"', svg)
    assert 'fill="#008ECF"' in svg


def test_a_table_taken_over_from_a_template_slide_leaves_the_pages_own_table_its_drawing(
    tmp_path: Path,
) -> None:
    _template(tmp_path / "t.pptx")
    prs = Presentation(str(tmp_path / "t.pptx"))
    history = prs.slides[1].shapes.add_table(2, 2, Inches(1), Inches(5), Inches(4), Inches(1))
    history.table.cell(0, 0).text = "版本"
    prs.save(str(tmp_path / "t.pptx"))
    deck = _build(tmp_path, _page('data-template-slide="2"', _TABLE))

    svg = slide_svg(deck, 0, tmp_path)

    page_table = svg[svg.find('id="risks"') :]
    assert "范围蔓延" in page_table
    assert "版本" not in page_table


def test_a_deck_without_a_template_gets_only_the_white_slide_under_it(tmp_path: Path) -> None:
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "01.svg").write_text(_page(), encoding="utf-8")
    assert build_deck(folder, tmp_path / "deck.pptx").ok

    svg = slide_svg(tmp_path / "deck.pptx", 0, tmp_path)

    beneath = svg.split('<text id="title"', 1)[0]
    assert beneath.endswith(
        '<g><rect x="0" y="0" width="1280.00" height="720.00" fill="#FFFFFF" /></g>'
    )


def test_custom_paths_gradients_and_rotation_are_drawn(tmp_path: Path) -> None:
    _template(tmp_path / "t.pptx")
    prs = Presentation(str(tmp_path / "t.pptx"))
    cover = prs.slides[0]
    width = prs.slide_width
    builder = cover.shapes.build_freeform(Emu(width // 2), 0, scale=1.0)
    builder.add_line_segments([(width, 0), (width, Emu(3000000))])
    wedge = builder.convert_to_shape()
    wedge.fill.gradient()
    wedge.fill.gradient_stops[0].color.rgb = RGBColor(0x0B, 0x4F, 0x4C)
    wedge.fill.gradient_stops[1].color.rgb = RGBColor(0x1A, 0x9C, 0x98)
    oval = cover.shapes.add_shape(9, Inches(9), Inches(4), Inches(2), Inches(2))
    oval.rotation = 20
    prs.save(str(tmp_path / "t.pptx"))
    deck = _build(tmp_path, _page('data-template-slide="1"'))

    svg = slide_svg(deck, 0, tmp_path)

    assert '<path d="M640.00,0.00 L1280.00,0.00 L1280.00,314.96 Z"' in svg
    assert 'stop-color="#0B4F4C"' in svg and 'fill="url(#tl-grad-1)"' in svg
    assert re.search(r'transform="rotate\(20\.00 [\d.]+ [\d.]+\)"><ellipse', svg)


def test_note_edit_preserves_the_templates_custom_notes_master(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from .test_deck_edit_safety import _snapshot

    template = tmp_path / "t.pptx"
    _template(template)
    prs = Presentation(template)
    [style] = prs.notes_master.element.xpath("./p:notesStyle/a:lvl1pPr/a:defRPr")
    style.set("sz", "1550")
    prs.save(template)

    page = _page('data-template-slide="1"', '<desc id="notes">Old note</desc>')
    deck = _build(tmp_path, page)
    master = Presentation(deck).notes_master.part.blob
    assert master == prs.notes_master.part.blob
    parts = slide_parts(deck, 0, tmp_path, bind_objects=True)

    def save():
        return save_slide(
            deck,
            0,
            source=parts["source"].replace("Old note", "New note"),
            version=parts["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )

    capture = PanelCheck.capture

    def wrong_note(check, candidate):
        frame = candidate.slides[0].notes_slide.notes_text_frame
        assert frame.text == "New note"
        frame.text = "Not requested"
        capture(check, candidate)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", wrong_note)
        with pytest.raises(SectionError, match="collateral"):
            save()
    assert _snapshot(tmp_path) == before
    assert save()["receipt"]["collateral"] == []
    saved = Presentation(deck)
    assert saved.notes_master.part.blob == master
    assert saved.slides[0].notes_slide.notes_text_frame.text == "New note"


@pytest.mark.parametrize("owner", ["slide_master", "slide_layout"])
def test_title_save_checks_inherited_template_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner: str
) -> None:
    from io import BytesIO

    from PIL import Image
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from .test_deck_edit_safety import _snapshot

    def layer(prs):
        layout = prs.slides[0].slide_layout
        return layout.slide_master if owner == "slide_master" else layout

    def logo_part(prs):
        [rel] = [r for r in layer(prs).part.rels.values() if r.reltype == RT.IMAGE]
        return rel.target_part

    path = tmp_path / "t.pptx"
    _template(path)
    template = Presentation(path)
    cover = template.slides[0]
    logo = cover.shapes[-1].element
    [blip] = logo.xpath(".//a:blip")
    rid = blip.get(qn("r:embed"))
    art = layer(template)
    logo.xpath(".//p:cNvPr")[0].set("id", "100")
    new_id = art.part.relate_to(cover.part.related_part(rid), RT.IMAGE)
    blip.set(qn("r:embed"), new_id)
    art.shapes._spTree.append(logo)
    cover.part.drop_rel(rid)
    template.save(path)

    deck = _build(tmp_path, _page('data-template-slide="1"'))
    original = Presentation(deck)
    assert all(r.reltype != RT.IMAGE for r in original.slides[0].part.rels.values())
    expected = logo_part(original).blob
    parts = slide_parts(deck, 0, tmp_path, bind_objects=True)

    def save():
        return save_slide(
            deck,
            0,
            source=parts["source"].replace("第三季度汇报", "Edited"),
            version=parts["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )

    capture = PanelCheck.capture

    def replace_logo(check, candidate):
        wrong = BytesIO()
        Image.new("RGB", (40, 20), "red").save(wrong, "PNG")
        assert logo_part(candidate).blob == expected != wrong.getvalue()
        logo_part(candidate)._blob = wrong.getvalue()
        capture(check, candidate)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", replace_logo)
        with pytest.raises(SectionError, match="collateral.*picture"):
            save()
    assert _snapshot(tmp_path) == before
    assert save()["receipt"]["requested"] == ["text slide 1 object title"]
    assert logo_part(Presentation(deck)).blob == expected


@pytest.mark.parametrize("slides", [("A", "B"), ("", "B"), ("A", "")])
@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("note", ["", "New note"])
def test_the_notes_of_any_slide_can_be_written_or_cleared(
    tmp_path: Path, slides: tuple[str, str], index: int, note: str
) -> None:
    """The first slide with notes decides where the notes master comes among the parts."""
    _template(tmp_path / "t.pptx")
    tag = '<desc id="notes">{}</desc>'
    pages = [_page('data-template-slide="1"', tag.format(n) if n else "") for n in slides]
    deck = _build(tmp_path, *pages)
    parts = slide_parts(deck, index, tmp_path, bind_objects=True)
    old = f"<aside>{slides[index]}</aside>" if slides[index] else "</section>"
    new = (f"<aside>{note}</aside>" if note else "") + ("" if slides[index] else "</section>")
    source = parts["source"].replace(old, new)

    receipt = save_slide(
        deck, index, source=source, version=parts["version"], resource_root=tmp_path, removed_ids=[]
    )["receipt"]

    assert receipt["collateral"] == []
    wanted = [note if i == index else n for i, n in enumerate(slides)]
    saved = Presentation(deck).slides
    found = [s.notes_slide.notes_text_frame.text if s.has_notes_slide else "" for s in saved]
    assert found == wanted
