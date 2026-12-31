"""Exercise the section requests that the New slide dialog sends on generated decks."""

from pathlib import Path
from unittest.mock import patch

import pytest
from coscribe_pptx.section_format import UnsafeRebuild
from lxml import etree
from pptx import Presentation

from coscribe.tools.office.pptx import (
    insert_slide,
    read_deck,
    save_slide,
    slide_parts,
    slide_svg,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck, view_arrange
from coscribe.tools.office.pptx.engine.history import read_log
from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

from .test_deck_arrange import NEW, _deck, _names
from .test_deck_edit import _deck as generated
from .test_deck_edit_safety import _snapshot
from .test_deck_sections import SECTION
from .test_local_slide_edit import _TITLE as svg_title
from .test_slide_html_neighbour import _TEXT

_TITLE = (
    '<h2 id="title" style="left:160px;top:110px;width:1600px;height:110px;'
    'font-size:72px">Heading</h2>'
)
_BODY = (
    '<p style="left:160px;top:280px;width:1600px;height:200px;'
    'font-size:40px;color:#5A6B7B">Body copy goes here.</p>'
)
_BULLETS = (
    '<ul style="left:160px;top:280px;width:1600px;height:520px;'
    'font-size:44px;color:#5A6B7B">'
    "<li>First point</li><li>Second point</li><li>Third point</li></ul>"
)
_TABLE = (
    '<table style="left:160px;top:280px;width:1600px;height:360px;'
    'font-size:36px;border-color:#CBD2DC">'
    "<tr><th>Item</th><th>Status</th></tr><tr><td>A</td><td>Ready</td></tr></table>"
)
_QUOTE = (
    '<h2 id="title" style="left:260px;top:340px;width:1400px;height:260px;'
    'font-size:72px;text-align:center">“A memorable line.”</h2>'
)
_CAPTION = (
    '<x-shape data-shape="rect" style="left:480px;top:120px;width:960px;'
    'height:600px;background:#E5E7EB"/>'
    '<p id="title" style="left:480px;top:750px;width:960px;height:60px;'
    'font-size:32px;text-align:center;color:#5A6B7B">Caption for the image.</p>'
)


def _layout(body: str) -> str:
    return (
        '<section style="background:#FFFFFF;color:#1E293B;font-family:Microsoft YaHei, Arial">'
        f"{body}</section>"
    )


@pytest.mark.parametrize(
    "body", ["", _TITLE + _BODY, _TITLE + _BULLETS, _TITLE + _TABLE, _QUOTE, _CAPTION]
)
def test_panel_layout_adds_a_real_svg_and_restores_the_previous_file(
    tmp_path: Path, body: str
) -> None:
    deck = _deck(tmp_path)
    original = deck.read_bytes()
    before = _names(deck)
    receipt = {}
    insert_slide(deck, 0, _layout(body), resource_root=tmp_path, receipt=receipt)
    assert _names(deck)[1] == "02-slide.svg"
    assert not receipt["unverified"]
    path = tmp_path / "pages/02-slide.svg"
    svg = etree.parse(path)
    assert svg.getroot().tag == "{http://www.w3.org/2000/svg}svg"
    assert not svg.findall(".//{*}foreignObject")
    assert not list(path.parent.glob("*.html"))
    inserted = Presentation(deck).slides[1]
    if body:
        assert inserted.shapes.title.text in {
            "Heading",
            "“A memorable line.”",
            "Caption for the image.",
        }
    if _BULLETS in body:
        assert inserted.shapes[-1].text == "First point\nSecond point\nThird point"
        preview = slide_svg(deck, 1, resource_root=tmp_path)
        assert preview.count("•") == 3
    if _TABLE in body:
        assert inserted.shapes[-1].table.cell(1, 1).text == "Ready"
    assert read_deck(deck)["changed"] is False
    after = deck.read_bytes()
    with patch("zipfile.time.localtime", return_value=(2007, 10, 10, 8, 9, 10, 2, 283, 0)):
        step_history(deck, -1, resource_root=tmp_path)
        assert deck.read_bytes() == original
        assert _names(deck) == before
        step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == after
    assert _names(deck)[1] == "02-slide.svg"
    assert build_deck(path.parent, deck, resource_root=tmp_path).ok


@pytest.mark.parametrize(
    ("first", "name", "neighbour"),
    [
        ("01.svg", "02.html", _TEXT),
        ("01.svg", "02.html", SECTION),
        ("01.svg", "02.HTML", SECTION),
        ("01.SVG", "02.html", _TEXT),
    ],
)
def test_insert_beside_a_section_restores_both_archives(
    tmp_path: Path, first: str, name: str, neighbour: str
) -> None:
    deck = generated(tmp_path, (first, svg_title), (name, neighbour))
    before = deck.read_bytes()
    insert_slide(deck, 0, _layout(_TITLE + _BULLETS), resource_root=tmp_path)
    assert _names(deck) == ["01-slide.svg", "02-slide.svg", "03-slide.html"]
    sibling = tmp_path / "pages/03-slide.html"
    assert sibling.read_text(encoding="utf-8") == neighbour
    after = deck.read_bytes()
    with patch("zipfile.time.localtime", return_value=(2007, 10, 10, 8, 9, 10, 2, 283, 0)):
        step_history(deck, -1, resource_root=tmp_path)
        assert deck.read_bytes() == before
        step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == after
    assert sibling.read_text(encoding="utf-8") == neighbour


def test_inserted_title_can_be_edited_without_converting_again(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    insert_slide(deck, 0, NEW, resource_root=tmp_path)
    d = slide_parts(deck, 1, tmp_path, bind_objects=True)
    assert ">New<" in d["source"]
    result = save_slide(
        deck,
        1,
        source=d["source"].replace(">New<", ">Revised<"),
        version=d["version"],
        resource_root=tmp_path,
        removed_ids=[],
    )
    assert result["name"] == "02-slide.svg"
    assert Presentation(deck).slides[1].shapes.title.text == "Revised"


@pytest.mark.parametrize(
    ("old", "new", "refusal"),
    [
        (">New<", ">Wrong<", UnexpectedChange),
        ("data-text-box=", 'transform="rotate(15 640 360)" data-text-box=', UnsafeRebuild),
    ],
)
def test_insert_cannot_publish_a_wrong_heading_or_drop_a_rotation(
    tmp_path: Path, old: str, new: str, refusal: type[Exception]
) -> None:
    deck = _deck(tmp_path)
    before = _snapshot(tmp_path)
    build = view_arrange.build_deck

    def changed(folder, *args, **kwargs):
        page = folder / "02-slide.svg"
        if page.exists():
            page.write_text(page.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
        return build(folder, *args, **kwargs)

    with (
        patch.object(view_arrange, "build_deck", side_effect=changed),
        pytest.raises(refusal),
    ):
        insert_slide(deck, 0, NEW, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_do_not_bind_an_unbuilt_source_to_the_old_archive(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    page = tmp_path / "pages/01-cover.svg"
    unbuilt = page.read_text(encoding="utf-8") + "\n\n"
    page.write_text(unbuilt, encoding="utf-8")
    insert_slide(deck, 0, NEW, resource_root=tmp_path)
    assert _names(deck)[1] == "02-slide.svg"
    log = read_log(page.parent)
    assert "zip_digest" not in log["states"][log["at"] - 1]
    step_history(deck, -1, resource_root=tmp_path)
    assert page.read_text(encoding="utf-8") == unbuilt


def _group_inserted_page(root: Path, body: str) -> Path:
    deck = _deck(root)
    insert_slide(deck, 0, _layout(body), resource_root=root)
    page = root / "pages/02-slide.svg"
    tree = etree.parse(page)
    outer = etree.SubElement(
        tree.getroot(),
        "{http://www.w3.org/2000/svg}g",
        id="message",
        transform="translate(40,20)",
    )
    inner = etree.SubElement(outer, outer.tag, transform="translate(20,40)")
    for text in tree.findall("./{*}text"):
        inner.append(text)
    tree.write(page, encoding="utf-8")
    assert build_deck(page.parent, deck, resource_root=root).ok
    return deck


def test_group_transform_moves_wrapping_text_and_sets_the_group_bounds(tmp_path: Path) -> None:
    # A title placeholder must leave its group. Use a normal named member here.
    deck = _group_inserted_page(tmp_path, _QUOTE.replace('id="title"', 'id="quote"'))
    group = Presentation(deck).slides[1].shapes[0]
    # Translation of (60, 60) SVG pixels or (90, 90) section pixels.
    # The centred heading starts at (260, 340) in the 1920 by 1080 section.
    assert group.name == "message"
    for shape in (group, group.shapes[0]):
        assert (shape.left, shape.top, shape.width) == (350 * 6350, 430 * 6350, 1400 * 6350)
    assert group.height == group.shapes[0].height > 0
    text = group.shapes[0].text_frame
    assert text.paragraphs[0].runs[0].font.size.pt == 36
    assert text.word_wrap
    source = slide_parts(deck, 1, tmp_path)["source"]
    assert "left:350px" in source and "top:430px" in source
    assert "text-align:center" in source and "font-size:72px" in source
    assert "height:260px" in source and "nowrap" not in source


def test_grouped_list_keeps_its_bullets_in_the_picture_and_editor(tmp_path: Path) -> None:
    deck = _group_inserted_page(tmp_path, _TITLE + _BULLETS)
    title = Presentation(deck).slides[1].shapes.title
    assert (title.left, title.top) == (250 * 6350, 200 * 6350)
    assert slide_svg(deck, 1, resource_root=tmp_path).count("•") == 3
    source = slide_parts(deck, 1, tmp_path)["source"]
    assert "<ul" in source and source.count("<li>") == 3
    assert "width:1600px" in source and "height:520px" in source


def test_box_translation_inside_a_group_moves_frame_editor_and_picture(tmp_path: Path) -> None:
    deck = _group_inserted_page(tmp_path, _QUOTE.replace('id="title"', 'id="quote"'))
    page = tmp_path / "pages/02-slide.svg"

    def anchor() -> tuple[float, float]:
        svg = etree.fromstring(slide_svg(deck, 1, resource_root=tmp_path).encode())
        text = svg.find(".//*[@id='quote']/{*}text")
        return float(text.get("x")), float(text.get("y"))

    x, y = anchor()
    tree = etree.parse(page)
    tree.find(".//{*}text").set("transform", "translate(40,20) translate(-10)")
    tree.write(page, encoding="utf-8")
    assert build_deck(page.parent, deck, resource_root=tmp_path).ok
    group = Presentation(deck).slides[1].shapes[0]
    for shape in (group, group.shapes[0]):
        assert (shape.left, shape.top) == (395 * 6350, 460 * 6350)
    source = slide_parts(deck, 1, tmp_path)["source"]
    assert "left:395px" in source and "top:460px" in source
    assert anchor() == (x + 45, y + 30)


@pytest.mark.parametrize(("transform", "x", "y"), [("", 270, 230), ("translate(40,20)", 315, 245)])
def test_box_converter_uses_each_axis_of_its_context(
    tmp_path: Path, transform: str, x: int, y: int
) -> None:
    from xml.etree import ElementTree as ET

    from coscribe_pptx._native_svg.svg_to_pptx.drawingml.context import ConvertContext
    from coscribe_pptx.compiler import NSDECL, PageReport, convert_element

    deck = _deck(tmp_path)
    insert_slide(deck, 0, _layout(_QUOTE), resource_root=tmp_path)
    node = ET.parse(tmp_path / "pages/02-slide.svg").find("./{*}text")
    if transform:
        node.set("transform", transform)
    # The converter can receive scale even though page preflight rejects scaled text groups.
    ctx = ConvertContext(defs={}).child(dx=50, dy=40, sx=0.75, sy=0.5)
    result = convert_element(node, ctx, PageReport("box"))
    shape = etree.fromstring(f"<w {NSDECL}>{result.xml}</w>")
    assert shape.find(".//{*}off").attrib == {"x": str(x * 6350), "y": str(y * 6350)}
    assert shape.find(".//{*}ext").get("cx") == str(1050 * 6350)
    assert shape.find(".//{*}rPr").get("sz") == "1800"
