"""The Slides panel's edits (decision 0016): a slide read as the editor's parts, and saved back
as a section, after which the deck is rebuilt; a save over a newer slide or a deck changed
outside coscribe is refused."""

from __future__ import annotations

import base64
from pathlib import Path

import coscribe_pptx.build
import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from coscribe.tools.office.pptx import (
    DeckChangedError,
    SectionError,
    SlideChanged,
    read_deck,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_engine import COVER
from .test_deck_sections import SECTION
from .test_deck_sections_objects import CHART


def _deck(tmp_path: Path, *slides: tuple[str, str]) -> Path:
    folder = tmp_path / "pages"
    (folder / "assets").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 44), (30, 120, 200)).save(folder / "assets" / "photo.png")
    for name, text in slides:
        (folder / name).write_text(text, encoding="utf-8")
    assert build_deck(folder, tmp_path / "deck.pptx", resource_root=tmp_path).ok
    return tmp_path / "deck.pptx"


def _picture(part: dict) -> str:
    return base64.b64decode(part["picture"].split(",", 1)[1]).decode("utf-8")


def test_a_section_reads_as_its_parts(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.html", SECTION), ("02.html", CHART))
    first = slide_parts(deck, 0, tmp_path)
    assert first["kind"] == "section" and first["source"] == SECTION
    kinds = [p["kind"] for p in first["parts"]]
    assert kinds == ["drawing", "text", "text", "text", "drawing", "drawing"]
    band, title = first["parts"][0], first["parts"][1]
    assert band["box"] == [0, 0, 1920, 16] and title["picture"] is None
    assert 'fill="#C2410C"' in _picture(band)
    assert "data:image/png;base64," in _picture(first["parts"][4])
    chart = slide_parts(deck, 1, tmp_path)["parts"]
    assert 'data-native="chart"' in _picture(chart[1]) and "data-icon" not in _picture(chart[2])


def test_an_svg_page_reads_as_a_section_and_is_left_as_it_is(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", COVER))
    parts = slide_parts(deck, 0, tmp_path)
    assert parts["kind"] == "page" and parts["source"].startswith("<section")
    assert (tmp_path / "pages" / "01.svg").is_file()
    assert not (tmp_path / "pages" / "01.html").exists()


def test_editing_an_svg_page_keeps_its_inherited_drawing_fill(tmp_path: Path) -> None:
    page = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" fill="#1269AC">
      <path id="ribbon" d="M 100 100 C 200 20 300 250 400 100 L 400 210 L 100 210 Z"/>
      <text id="title" x="600" y="400" font-size="48">Before</text>
    </svg>
    """
    deck = _deck(tmp_path, ("01.svg", page))
    read = slide_parts(deck, 0, tmp_path)
    drawing = next(part for part in read["parts"] if part["kind"] == "drawing")
    assert 'fill="#1269AC"' in _picture(drawing)

    save_slide(
        deck,
        0,
        source=read["source"].replace("Before", "After"),
        version=read["version"],
        resource_root=tmp_path,
    )
    updated = slide_parts(deck, 0, tmp_path)
    drawing = next(part for part in updated["parts"] if part["kind"] == "drawing")
    assert 'fill="#1269AC"' in _picture(drawing)
    assert "After" in updated["source"]


def test_a_save_writes_the_section_and_builds_the_deck(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", COVER), ("02.html", SECTION))
    read = slide_parts(deck, 0, tmp_path)
    moved = read["source"].replace("<section", '<section data-transition="fade"', 1)
    saved = save_slide(deck, 0, source=moved, version=read["version"], resource_root=tmp_path)
    assert saved["name"] == "01.html" and saved["version"] != read["version"]
    assert not (tmp_path / "pages" / "01.svg").exists()
    view = read_deck(deck)
    assert [s["kind"] for s in view["slides"]] == ["section", "section"]
    assert view["slides"][0]["transition"] == "fade" and not view["changed"]

    package = deck.read_bytes()
    again = save_slide(deck, 0, source=moved, version=saved["version"], resource_root=tmp_path)
    # Rebuilding identical source can change ZIP timestamps. The version covers
    # the actual package and must match what a new editor would read.
    current = slide_parts(deck, 0, tmp_path)
    assert current["source"] == moved
    assert again["version"] == current["version"]
    assert (again["version"] == saved["version"]) == (deck.read_bytes() == package)
    with pytest.raises(SlideChanged):
        save_slide(deck, 0, source=moved, version=read["version"], resource_root=tmp_path)


def test_a_save_that_would_lose_work_or_is_not_a_section_is_refused(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.html", SECTION))
    version = slide_parts(deck, 0, tmp_path)["version"]
    with pytest.raises(SectionError):
        save_slide(
            deck, 0, source="<section><script/></section>", version=version, resource_root=tmp_path
        )
    prs = Presentation(str(deck))
    prs.slides[0].shapes.add_textbox(0, 0, 100, 100).text = "typed in PowerPoint"
    prs.save(str(deck))
    with pytest.raises(DeckChangedError):
        save_slide(deck, 0, source=SECTION, version=version, resource_root=tmp_path)
    assert (tmp_path / "pages" / "01.html").read_text(encoding="utf-8") == SECTION


def test_editing_text_keeps_two_local_svg_pictures(tmp_path: Path) -> None:
    (tmp_path / "pages" / "assets").mkdir(parents=True)
    Image.new("RGB", (72, 48), (210, 80, 40)).save(tmp_path / "pages" / "assets" / "second.png")
    page = COVER.replace(
        "</svg>",
        '<image href="assets/photo.png" x="100" y="100" width="160" height="100" opacity="0.8"/>'
        '<g transform="translate(40 0)">'
        '<image href="assets/second.png" x="320" y="100" width="160" height="100"/>'
        '</g></svg>',
    )
    deck = _deck(tmp_path, ("01.svg", page))

    def pictures() -> list[tuple[int, int, int, int, bytes]]:
        return [
            (s.left, s.top, s.width, s.height, s.image.blob)
            for s in Presentation(str(deck)).slides[0].shapes
            if s.shape_type == MSO_SHAPE_TYPE.PICTURE
        ]

    before = pictures()
    assert len(before) == 2 and before[0][4] != before[1][4]

    slide = slide_parts(deck, 0, tmp_path)
    edited = slide["source"].replace("第三季度经营回顾", "Updated")
    assert edited != slide["source"]
    saved = save_slide(deck, 0, source=edited, version=slide["version"], resource_root=tmp_path)
    assert not saved["problems"]
    after = pictures()
    for old, new in zip(before, after, strict=True):
        assert new[:4] == pytest.approx(old[:4], rel=0, abs=10)
        assert new[4] == old[4]
    assert sum(
        part["picture"] is not None and "data:image/png;base64," in _picture(part)
        for part in slide["parts"]
    ) == 2

    step_history(deck, -1, resource_root=tmp_path)
    assert pictures() == before
    step_history(deck, 1, resource_root=tmp_path)
    assert pictures() == after


def test_an_inserted_picture_is_kept_in_the_decks_assets(tmp_path: Path) -> None:
    import io

    from coscribe.tools.office.pptx import add_slide_asset

    deck = _deck(tmp_path, ("01.html", SECTION))
    png = io.BytesIO()
    Image.new("RGB", (40, 20)).save(png, "PNG")
    version = slide_parts(deck, 0, tmp_path)["version"]

    def upload(name: str, data: bytes) -> dict:
        return add_slide_asset(deck, name, data, index=0, version=version)

    first = upload("My photo!.png", png.getvalue())
    second = upload("My photo!.png", png.getvalue())
    assert (first["src"], first["width"], first["height"]) == ("assets/My-photo.png", 40, 20)
    assert second["src"] == "assets/My-photo-2.png"
    assert (tmp_path / "pages" / "assets" / "My-photo-2.png").is_file()
    with pytest.raises(ValueError):
        upload("x.png", b"<svg/>")
    with pytest.raises(ValueError):
        upload("../../x.png", b"\x89PNG" + b"0" * 100)


def test_icons_and_inherited_shapes_survive_editing(tmp_path: Path) -> None:
    page = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" fill="#1269AC">
      <g transform="translate(80 100)">
        <use data-icon="ship" width="48" height="48"/>
        <text x="100" y="40" font-size="32">Before</text>
      </g>
      <use data-icon="ship" x="600" y="300" width="48" height="48" stroke-width="3"/>
      <g transform="translate(200 400)"><rect width="120" height="60"/></g>
      <circle cx="900" cy="500" r="30"/>
    </svg>"""
    deck = _deck(tmp_path, ("01.svg", page))
    read = slide_parts(deck, 0, tmp_path)

    def check_drawings(read: dict) -> None:
        drawings = [_picture(p) for p in read["parts"] if p["kind"] == "drawing"]
        assert len(drawings) == 4
        assert all("<path" in svg for svg in drawings[:2])
        assert 'stroke-width="3"' in drawings[1]
        assert all('fill="#1269AC"' in svg for svg in drawings[2:])

    check_drawings(read)
    save_slide(
        deck,
        0,
        source=read["source"].replace("Before", "After"),
        version=read["version"],
        resource_root=tmp_path,
    )
    updated = slide_parts(deck, 0, tmp_path)
    check_drawings(updated)
    assert "After" in updated["source"]


def test_full_hd_text_stays_on_the_canvas_when_edited(tmp_path: Path) -> None:
    page = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080">
      <text x="1500" y="950" font-size="40">Before</text>
    </svg>"""
    deck = _deck(tmp_path, ("01.svg", page))
    read = slide_parts(deck, 0, tmp_path)
    x, y, w, h = read["parts"][0]["box"]
    assert x < 1500 < x + w <= 1920 and y < 950 < y + h <= 1080
    assert "font-size:40px" in read["source"]
    save_slide(
        deck,
        0,
        source=read["source"].replace("Before", "After"),
        version=read["version"],
        resource_root=tmp_path,
    )
    prs = Presentation(deck)
    shape = next(s for s in prs.slides[0].shapes if s.has_text_frame and s.text == "After")
    assert shape.left / prs.slide_width == pytest.approx(1500 / 1920, abs=0.005)


def test_full_hd_text_keeps_its_geometry_when_a_different_slide_is_saved(tmp_path: Path) -> None:
    page = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080">
      <text x="1500" y="950" font-size="40">Before</text>
    </svg>"""
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", page))

    def geometry() -> tuple[float, ...]:
        prs = Presentation(deck)
        shape = next(s for s in prs.slides[1].shapes if s.has_text_frame and s.text == "Before")
        return (
            shape.left / prs.slide_width,
            shape.top / prs.slide_height,
            shape.width / prs.slide_width,
            shape.height / prs.slide_height,
        )

    before = geometry()
    read = slide_parts(deck, 0, tmp_path)
    save_slide(
        deck,
        0,
        source=read["source"].replace("Before", "After"),
        version=read["version"],
        resource_root=tmp_path,
    )
    assert "After" in slide_parts(deck, 0, tmp_path)["source"]
    assert geometry() == pytest.approx(before)
    assert (tmp_path / "pages/02.svg").read_text(encoding="utf-8") == page


def test_saving_another_slide_preserves_full_hd_chart_and_table_bounds(tmp_path: Path) -> None:
    from .test_deck_engine_native import _CHART, _TABLE, _page

    first = _page().replace("1280 720", "1920 1080")
    chart = _CHART.replace(
        '"type": "column"',
        '"type": "line", "line_style": "lineMarker", "marker_size": 24, "font_size": 24',
    )
    table = _TABLE.replace('"columns":', '"style": {"font_size": 24}, "columns":')
    second = _page(chart, table).replace("1280 720", "1920 1080")
    deck = _deck(tmp_path, ("01.svg", first), ("02.svg", second))

    def bounds() -> dict[str, tuple[float, ...]]:
        prs = Presentation(deck)
        return {
            s.name: (
                s.left / prs.slide_width,
                s.top / prs.slide_height,
                s.width / prs.slide_width,
                s.height / prs.slide_height,
            )
            for s in prs.slides[1].shapes
            if s.has_chart or s.has_table
        }

    def styling() -> tuple[float, ...]:
        prs = Presentation(deck)
        chart, table = [s for s in prs.slides[1].shapes if s.has_chart or s.has_table]
        fonts = [
            int(node.get("sz"))
            for root in (chart.chart._element, table._element)
            for node in root.xpath(".//a:defRPr[@sz] | .//a:rPr[@sz]")
        ]
        assert fonts
        [marker] = chart.chart._element.xpath(".//c:marker/c:size")
        diameter = int(marker.get("val"))
        assert diameter == (18 if prs.slide_width == 1920 * 9525 else 12)
        return tuple(v * 1920 / prs.slide_width for v in fonts)

    before, sizes = bounds(), styling()
    assert set(before) == {"revenue", "regions"}
    read = slide_parts(deck, 0, tmp_path)
    save_slide(
        deck,
        0,
        source=read["source"].replace("华东增长最快", "Edited"),
        version=read["version"],
        resource_root=tmp_path,
    )
    after = bounds()
    for name in before:
        assert after[name] == pytest.approx(before[name])
    assert styling() == pytest.approx(sizes, abs=1)


def test_full_hd_effects_keep_their_size_when_another_slide_is_saved(tmp_path: Path) -> None:
    first = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080">
      <text x="100" y="100" font-size="40">Before</text>
    </svg>"""
    second = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080">
      <defs>
        <filter id="shade">
          <feDropShadow flood-opacity="0.5" dx="0" dy="12" stdDeviation="9"/>
        </filter>
        <filter id="halo">
          <feDropShadow flood-opacity="0.5" dx="0" dy="0" stdDeviation="12"/>
        </filter>
      </defs>
      <rect x="200" y="200" width="360" height="180" fill="#1269AC" filter="url(#shade)"/>
      <rect x="800" y="200" width="360" height="180" fill="#1269AC" filter="url(#halo)"/>
    </svg>"""
    deck = _deck(tmp_path, ("01.svg", first), ("02.svg", second))

    def effects() -> tuple[float, ...]:
        prs = Presentation(deck)
        slide = prs.slides[1]._element
        [shadow] = slide.xpath(".//a:outerShdw")
        [glow] = slide.xpath(".//a:glow")
        lengths = shadow.get("blurRad"), shadow.get("dist"), glow.get("rad")
        return tuple(int(size) * 1920 / prs.slide_width for size in lengths)

    before = effects()
    read = slide_parts(deck, 0, tmp_path)
    save_slide(
        deck,
        0,
        source=read["source"].replace("Before", "After"),
        version=read["version"],
        resource_root=tmp_path,
    )
    assert effects() == pytest.approx(before, abs=1)


def test_full_hd_chartex_style_scales_title_and_axis_fonts() -> None:
    from xml.etree import ElementTree

    from coscribe_pptx._native_svg.svg_to_pptx.native_objects.chartex import _chart_ex_style_xml
    from coscribe_pptx._page_scale import scale_charts

    name = "ppt/charts/style1.xml"
    parts = {name: _chart_ex_style_xml()}
    scale_charts(parts, 2 / 3)
    style = ElementTree.fromstring(parts[name])
    ns = {"cs": "http://schemas.microsoft.com/office/drawing/2012/chartStyle"}
    for role, size in (("title", "1241"), ("categoryAxis", "798")):
        font = style.find(f"cs:{role}/cs:defRPr", ns)
        assert font is not None and font.get("sz") == size


def test_stack_children_need_their_own_identity_when_copied_or_removed() -> None:
    from coscribe.tools.office.pptx.engine import object_ids

    original = '<section><x-stack id="group"><p>A</p></x-stack></section>'
    source, ids = object_ids.identify(original, "s")
    group, child = ids
    assert group == "group" and child.startswith("obj-")
    assert object_ids.identify(source, "s") == (source, ids)
    duplicate = source.replace("</x-stack>", f'<p id="{child}">B</p></x-stack>')
    assert not object_ids.matches(duplicate, ids, [])
    copied = duplicate.replace(child, "new-" + "a" * 32, 1)
    assert object_ids.matches(copied, ids, [])
    assert not object_ids.matches("<section/>", ids, [group])
    assert object_ids.matches("<section/>", ids, [group, child])


def test_a_deck_built_before_its_theme_had_the_page_fonts_can_still_be_edited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def theme(deck: Path) -> bytes:
        return Presentation(str(deck)).slide_masters[0].part.part_related_by(RT.THEME).blob

    with monkeypatch.context() as older:
        older.setattr(coscribe_pptx.build, "set_deck_fonts", lambda prs, fonts=None: {})
        deck = _deck(tmp_path, ("01.svg", COVER), ("02.html", SECTION))
    before = theme(deck)
    read = slide_parts(deck, 1, tmp_path)

    save_slide(
        deck,
        1,
        source=read["source"].replace("<section", '<section data-transition="fade"', 1),
        version=read["version"],
        resource_root=tmp_path,
    )

    assert theme(deck) == before
    assert b'typeface="Calibri"' in before
