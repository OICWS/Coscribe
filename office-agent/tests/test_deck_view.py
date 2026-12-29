"""The Slides panel's view of a deck (decision 0016): the slides of a deck built from pages, and
each slide as one SVG an image can draw, with the native charts and tables drawn as the build
wrote them."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from lxml import etree
from PIL import Image

from coscribe.tools.files import FileToolkit
from coscribe.tools.office.pptx import (
    NotBuiltFromPages,
    deck_basic_fonts,
    deck_html,
    deck_pdf,
    read_deck,
    slide_svg,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_engine import CARDS, COVER
from .test_svg_to_section import OBJECTS


def _deck(tmp_path: Path, *pages: str) -> Path:
    folder = tmp_path / "pages"
    folder.mkdir()
    Image.new("RGB", (96, 44), (30, 120, 200)).save(folder / "photo.png")
    for i, page in enumerate(pages, start=1):
        kind = "html" if page.startswith("<section") else "svg"
        (folder / f"{i:02d}.{kind}").write_text(page, encoding="utf-8")
    assert build_deck(folder, tmp_path / "deck.pptx", resource_root=tmp_path).ok
    return tmp_path / "deck.pptx"


def test_the_deck_lists_its_slides_as_built(tmp_path: Path) -> None:
    deck = _deck(tmp_path, COVER, CARDS, OBJECTS)
    view = read_deck(deck)
    assert view["title"] == "deck" and view["folder"] == "pages" and not view["changed"]
    assert [s["name"] for s in view["slides"]] == ["01.svg", "02.svg", "03.svg"]
    assert {s["kind"] for s in view["slides"]} == {"page"}
    third = view["slides"][2]
    assert third["notes"] == "先讲收入。\n再讲区域。" and third["background"] == "#F7F5F0"

    page = tmp_path / "pages" / "02.svg"
    page.write_text(
        page.read_text(encoding="utf-8").replace("</svg>", "<rect/></svg>"), encoding="utf-8"
    )
    assert read_deck(deck)["changed"]


def test_moving_a_finished_deck_over_its_delivery_name_keeps_its_pages(tmp_path: Path) -> None:
    target = _deck(tmp_path, COVER)
    final = tmp_path / "deck-final.pptx"
    assert build_deck(tmp_path / "pages", final, resource_root=tmp_path).ok

    FileToolkit(tmp_path).move_file(final.name, target.name, overwrite=True)

    view = read_deck(target)
    assert view["folder"] == "pages" and not view["changed"]
    assert len(view["slides"]) == 1
    assert not final.exists()


def test_a_finished_deck_from_other_pages_replaces_the_old_record(tmp_path: Path) -> None:
    target = _deck(tmp_path, COVER)
    final_pages = tmp_path / "final-pages"
    final_pages.mkdir()
    for i, page in enumerate((COVER, CARDS), start=1):
        (final_pages / f"{i:02d}.svg").write_text(page, encoding="utf-8")
    assert build_deck(final_pages, tmp_path / "deck-final.pptx", resource_root=tmp_path).ok

    FileToolkit(tmp_path).move_file("deck-final.pptx", target.name, overwrite=True)

    view = read_deck(target)
    assert view["folder"] == "final-pages" and not view["changed"]
    assert len(view["slides"]) == 2
    assert not (tmp_path / "pages" / "build.json").exists()


def test_a_renamed_workspace_keeps_its_decks(tmp_path: Path) -> None:
    (tmp_path / "before").mkdir()
    _deck(tmp_path / "before", COVER)
    moved = tmp_path / "after"
    (tmp_path / "before").rename(moved)

    assert read_deck(moved / "deck.pptx")["folder"] == "pages"
    assert build_deck(moved / "pages", moved / "deck.pptx", resource_root=moved).ok


def test_a_deck_renamed_outside_coscribe_is_found_by_its_slides(tmp_path: Path) -> None:
    deck = _deck(tmp_path, COVER)
    renamed = deck.rename(tmp_path / "report.pptx")

    assert read_deck(renamed)["folder"] == "pages"
    assert build_deck(tmp_path / "pages", renamed, resource_root=tmp_path).ok


def test_a_deck_moved_to_another_folder_takes_its_pages(tmp_path: Path) -> None:
    _deck(tmp_path, COVER)
    (tmp_path / "out").mkdir()

    FileToolkit(tmp_path).move_file("deck.pptx", "out/deck.pptx")

    assert read_deck(tmp_path / "out" / "deck.pptx")["folder"] == "pages"
    assert not (tmp_path / "pages").exists()


def test_a_build_that_fails_while_saving_leaves_the_deck_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pptx.presentation import Presentation as Deck

    deck = _deck(tmp_path, COVER)
    before = deck.read_bytes()

    def half_written(self: Deck, file: str) -> None:
        Path(file).write_bytes(b"PK")
        raise OSError("disk full")

    monkeypatch.setattr(Deck, "save", half_written)
    with pytest.raises(OSError, match="disk full"):
        build_deck(tmp_path / "pages", deck, resource_root=tmp_path)

    assert deck.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["deck.pptx", "pages"]


def test_a_slide_is_one_svg_with_nothing_outside_it(tmp_path: Path) -> None:
    deck = _deck(tmp_path, OBJECTS)
    svg = slide_svg(deck, 0, tmp_path)
    assert "data-icon" not in svg and 'href="data:image/png;base64,' in svg
    assert "photo.png" not in svg and "metadata" not in svg
    # The table's cells and the chart's bars, as the build wrote them.
    assert "5,410" in svg and "合计" in svg
    assert 'data-native="table"' in svg and 'data-native="chart"' in svg
    assert svg.count('fill="#4472C4"') == 2
    with pytest.raises(IndexError):
        slide_svg(deck, 1, tmp_path)


def test_a_slide_runs_and_fetches_nothing(tmp_path: Path) -> None:
    # The build refuses these; a page changed after it is drawn all the same.
    deck = _deck(tmp_path, OBJECTS)
    page = tmp_path / "pages" / "01.svg"
    page.write_text(
        OBJECTS.replace(
            "</svg>",
            '<script>alert(1)</script><rect onclick="alert(1)" width="1" height="1"/>'
            '<image href="https://example.com/a.png" width="1" height="1"/>'
            '<image href="../../outside.png" width="1" height="1"/></svg>',
        ),
        encoding="utf-8",
    )
    Image.new("RGB", (4, 4)).save(tmp_path.parent / "outside.png")
    svg = slide_svg(deck, 0, tmp_path)
    assert "script" not in svg and "onclick" not in svg
    assert "example.com" not in svg and "outside.png" not in svg
    assert len(re.findall(r"<image", svg)) == 3 and svg.count('href="data:') == 1


def test_a_deck_not_built_from_pages_is_named_so(tmp_path: Path) -> None:
    from pptx import Presentation

    Presentation().save(str(tmp_path / "own.pptx"))
    with pytest.raises(NotBuiltFromPages):
        read_deck(tmp_path / "own.pptx")


def test_the_web_page_holds_every_slide_and_fetches_nothing(tmp_path: Path) -> None:
    page = deck_html(_deck(tmp_path, COVER, CARDS, OBJECTS), tmp_path)
    assert page.count("data:image/svg+xml;base64,") == 3
    assert "<title>deck</title>" in page
    assert not re.search(r"""(src|href)=["']?https?:""", page)


def test_the_pdf_has_a_page_per_slide(tmp_path: Path) -> None:
    import pypdfium2

    data = deck_pdf(_deck(tmp_path, COVER, OBJECTS), tmp_path)
    pdf = pypdfium2.PdfDocument(data)
    assert len(pdf) == 2
    width, height = pdf[0].get_size()
    assert (round(width), round(height)) == (960, 540)


def test_basic_fonts_swap_only_the_faces_a_computer_may_lack(tmp_path: Path) -> None:
    import zipfile

    page = COVER.replace('font-family="', 'font-family="Noto Serif SC, ', 1)
    deck = _deck(tmp_path, page, CARDS)
    out = tmp_path / "basic.pptx"
    out.write_bytes(deck_basic_fonts(deck))
    faces = set()
    with zipfile.ZipFile(out) as package:
        for name in package.namelist():
            if name.endswith(".xml"):
                xml = package.read(name).decode()
                faces |= set(re.findall(r'<a:(?:latin|ea|cs)\b[^>]*?typeface="([^"]*)"', xml))
    assert faces and not any("Noto" in f for f in faces)
    # The theme's per-script faces (<a:font script="Jpan">) ship with Office and stay.
    assert {f for f in faces if f and not f.startswith("+")} <= {
        "Arial", "Calibri", "Calibri Light", "Times New Roman", "Microsoft YaHei", "SimSun",
    }  # fmt: skip
    from pptx import Presentation

    assert len(Presentation(str(out)).slides) == 2


def test_each_slide_names_the_elements_a_comment_can_be_put_on(tmp_path: Path) -> None:
    slides = read_deck(_deck(tmp_path, OBJECTS))["slides"]
    labels = [e["label"] for e in slides[0]["elements"]]
    assert 'Title "区域表现"' in labels
    assert {"Chart", "Table", "Picture"} <= set(labels)
    chart = next(e for e in slides[0]["elements"] if e["label"] == "Chart")
    # The page's chart frame: x 640, y 160, 560 × 400 on a 1280 × 720 page.
    assert [round(v, 3) for v in chart["box"]] == [0.5, 0.222, 0.438, 0.556]


def test_comments_are_kept_beside_the_pages(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx import (
        CommentNotFound,
        add_comment,
        delete_comment,
        read_comments,
        reply_to_comment,
        resolve_comment,
    )

    deck = _deck(tmp_path, COVER, CARDS)
    before = read_deck(deck)
    first = add_comment(
        deck, slide="01", x=0.2, y=1.4, element="Title", text=" 换个标题 ", author="ana", sent=True
    )
    second = add_comment(
        deck, slide="02", x=0.5, y=0.5, element="Shape", text="ok", author="ana", sent=False
    )
    reply_to_comment(deck, first["id"], text="Changed it.", author="coscribe", by="coscribe")
    after = read_deck(deck)
    assert after["version"] != before["version"]
    assert after["slides"][0]["version"] == before["slides"][0]["version"]
    resolve_comment(deck, first["id"], True)
    delete_comment(deck, second["id"])

    (comment,) = read_comments(deck)
    assert comment["text"] == "换个标题" and comment["y"] == 1.0 and comment["resolved"]
    assert comment["replies"][0]["author"] == "coscribe"
    assert (tmp_path / "pages" / "comments.json").is_file()
    with pytest.raises(CommentNotFound):
        resolve_comment(deck, second["id"], True)
    with pytest.raises(ValueError):
        add_comment(deck, slide="01", x=0, y=0, element="", text="  ", author="a", sent=False)
    (tmp_path / "pages" / "comments.json").write_text("{not json", encoding="utf-8")
    assert read_comments(deck) == []


def test_a_deck_coscribe_did_not_build_is_drawn_read_only_through_the_office_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The office program writes the PDF once per version of the file; each slide is its page."""
    import pypdfium2 as pdfium
    from pptx import Presentation

    from coscribe.tools.office.pptx import NotBuiltFromPages, foreign_deck, foreign_slide_svg
    from coscribe.tools.office.pptx.engine import view_foreign

    deck = tmp_path / "theirs.pptx"
    prs = Presentation()
    for text in ("First note", ""):
        notes = prs.slides.add_slide(prs.slide_layouts[6]).notes_slide
        notes.notes_text_frame.text = text
    # The second notes page holds only the slide's picture and a number.
    body = notes.notes_placeholder._element
    body.getparent().remove(body)
    prs.save(str(deck))
    calls: list[Path] = []

    def office(source: Path, target: Path, to_format: str, timeout: float) -> str:
        calls.append(source)
        pdf = pdfium.PdfDocument.new()
        for _ in range(2):
            pdf.new_page(960, 540)
        pdf.save(str(target))
        return "PowerPoint.Application"

    monkeypatch.setattr(view_foreign, "convert", office)
    state = tmp_path / "state"
    read = foreign_deck(deck, state)
    assert read["readOnly"] is True and [s["name"] for s in read["slides"]] == [
        "slide 1",
        "slide 2",
    ]
    assert [s["notes"] for s in read["slides"]] == ["First note", ""]
    svg = foreign_slide_svg(deck, 1, state)
    assert 'viewBox="0 0 1280 720"' in svg and "data:image/png;base64," in svg
    assert len(calls) == 1  # the second read found the PDF made for this version of the file
    with pytest.raises(IndexError):
        foreign_slide_svg(deck, 2, state)

    monkeypatch.setattr(view_foreign, "convert", lambda *a: None)
    monkeypatch.setattr(view_foreign, "convert_with_libreoffice", lambda *a, **kw: None)
    (tmp_path / "other.pptx").write_bytes(deck.read_bytes())
    with pytest.raises(NotBuiltFromPages):
        foreign_deck(tmp_path / "other.pptx", state)


def test_imported_titles_keep_their_layout_bounds_and_stacking_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    from coscribe.tools.office.pptx import foreign_deck
    from coscribe.tools.office.pptx.engine import view_foreign

    deck = tmp_path / "titles.pptx"
    prs = Presentation()
    page = prs.slides.add_slide(prs.slide_layouts[5])
    title = page.shapes.title
    title.text = "Annual report"
    overlay = page.shapes.add_textbox(Inches(6), Inches(1), Inches(2), Inches(1))
    overlay.text = "Draft"
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Same layout"
    unknown = prs.slides.add_slide(prs.slide_layouts[5]).shapes.title
    unknown._element.xpath(".//p:ph")[0].set("idx", "42")
    prs.save(str(deck))
    original = deck.read_bytes()
    monkeypatch.setattr(view_foreign, "_pdf", lambda *_: None)
    read = foreign_deck(deck, tmp_path)
    first, second = read["slides"][0]["elements"]
    assert first["id"] == str(title.shape_id) and second["id"] == str(overlay.shape_id)
    assert first["label"] == 'Title "Annual report"'
    assert read["slides"][1]["elements"][0]["box"] == first["box"]
    assert read["slides"][2]["elements"] == []
    assert first["box"] == [
        title.left / prs.slide_width,
        title.top / prs.slide_height,
        title.width / prs.slide_width,
        title.height / prs.slide_height,
    ]
    assert deck.read_bytes() == original


def test_native_wrap_uses_only_the_matching_rendered_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pptx import Presentation
    from pptx.util import Inches
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen.canvas import Canvas

    from coscribe.tools.office.pptx.engine import view_foreign

    deck = tmp_path / "wrap.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pdf = tmp_path / "wrap.pdf"
    canvas = Canvas(str(pdf), pagesize=(720, 540))
    for i, last in enumerate(("annual forecasts", "forecasts", "other content")):
        box = slide.shapes.add_textbox(Inches(1), Inches(2 * i), Inches(6), Inches(2))
        box.text = "Quarterly results and annual forecasts"
        box.text_frame.word_wrap = True
        canvas.drawString(80, 490 - 144 * i, "Quarterly results and" + (" annual" if i else ""))
        canvas.drawString(80, 470 - 144 * i, last)
    canvas.save()
    prs.save(str(deck))
    monkeypatch.setattr(view_foreign, "_pdf", lambda *_: pdf)
    page = view_foreign.foreign_deck(deck, tmp_path)["native"]["slides"][0]
    styles = [item["textStyle"] for item in page["objects"]]
    assert styles[0]["previewLines"] == ["Quarterly results and", "annual forecasts"]
    assert styles[1]["previewLines"] == ["Quarterly results and annual", "forecasts"]
    assert "previewLines" not in styles[2]
    # At 25% zoom a wider local substitute can wrap at the right word
    # but still be over 20 screen pixels wider than the preview.
    for style in styles[:2]:
        longest = max(stringWidth(line, "Helvetica", 12) for line in style["previewLines"])
        assert style["previewWidth"] * 432 == pytest.approx(longest, abs=3)
    assert "previewWidth" not in styles[2]


_CHART_BOX = "left:100px;top:100px;width:1500px;height:900px"


def _native(tmp_path: Path, body: str) -> Any:
    """The drawing of the one chart or table of a slide."""
    svg = etree.fromstring(slide_svg(_deck(tmp_path, f"<section>{body}</section>"), 0, tmp_path))
    [drawing] = [g for g in svg.iter("{*}g") if g.get("data-native")]
    return drawing


def _chart(tmp_path: Path, **spec: Any) -> Any:
    spec = {"type": "column", "categories": ["x", "y"], **spec}
    spec["series"] = [
        {"name": name, "values": values} for name, values in zip("AB", spec["series"], strict=False)
    ]
    return _native(tmp_path, f'<x-chart style="{_CHART_BOX}">{json.dumps(spec)}</x-chart>')


def _bars(drawing: Any, vertical: bool) -> dict[str, list[tuple[float, float]]]:
    """The two ends of each bar by its colour, along the value axis."""
    found: dict[str, list[tuple[float, float]]] = {"4472C4": [], "ED7D31": []}
    at, size = ("y", "height") if vertical else ("x", "width")
    for rect in drawing.iter("{*}rect"):
        colour = rect.get("fill", "").lstrip("#")
        if colour in found:
            start = float(rect.get(at, ""))
            found[colour].append((start, start + float(rect.get(size, ""))))
    return found


@pytest.mark.parametrize("kind", ["column", "bar"])
@pytest.mark.parametrize("grouping", ["stacked", "percentStacked"])
def test_stacked_bars_grow_away_from_zero_on_both_sides(  # Bug 162
    tmp_path: Path, kind: str, grouping: str
) -> None:
    drawing = _chart(tmp_path, type=kind, grouping=grouping, series=[[80, 40], [-20, 60]])

    bars = _bars(drawing, kind == "column")
    (up, down), (first, second) = zip(bars["4472C4"], bars["ED7D31"], strict=True)
    if kind == "column":  # y grows downwards
        assert up[1] == pytest.approx(down[0], abs=0.02)
        assert first[0] == pytest.approx(second[1], abs=0.02)
    else:
        assert up[0] == pytest.approx(down[1], abs=0.02)
        assert first[1] == pytest.approx(second[0], abs=0.02)
    lengths = [b - a for a, b in (up, down, first, second)]
    assert [round(n / lengths[1], 2) for n in lengths] == [4, 1, 2, 3]


@pytest.mark.parametrize("axis", [{}, {"minimum": 0, "maximum": 1}, {"number_format": "0%"}])
def test_shares_of_the_whole_end_at_100_percent(  # Bug 187
    tmp_path: Path, axis: dict[str, Any]
) -> None:
    drawing = _chart(
        tmp_path, grouping="percentStacked", series=[[50, 1], [50, 3]], axes={"value": axis}
    )

    labels = ["".join(text.itertext()) for text in drawing.iter("{*}text")]
    assert [label for label in labels if "%" in label] == ["0%", "20%", "40%", "60%", "80%", "100%"]
    bars = _bars(drawing, vertical=True)
    halves, quarters = zip(bars["4472C4"], bars["ED7D31"], strict=True)
    assert halves[0][1] - halves[1][0] == pytest.approx(quarters[0][1] - quarters[1][0], abs=0.05)
    assert 100 <= halves[1][0] < halves[0][1] <= 1000


def test_a_bar_beyond_the_end_of_its_axis_is_cut_off_there(tmp_path: Path) -> None:
    axis = {"minimum": 20, "maximum": 60}
    drawing = _chart(tmp_path, series=[[90, 40], [10, 60]], axes={"value": axis})

    bars = _bars(drawing, vertical=True)
    full, half = bars["4472C4"]
    below, _top = bars["ED7D31"]
    assert full[1] - full[0] == pytest.approx(2 * (half[1] - half[0]), abs=0.05)
    assert below[0] == below[1]


def _outlines(drawing: Any, tag: str) -> list[list[tuple[float, float]]]:
    return [
        [(float(x), float(y)) for x, y in (p.split(",") for p in shape.get("points").split())]
        for shape in drawing.iter(f"{{*}}{tag}")
    ]


def test_a_line_beyond_the_end_of_its_axis_keeps_its_slope(tmp_path: Path) -> None:
    drawing = _chart(
        tmp_path,
        type="line",
        categories=["x", "y", "z", "w"],
        series=[[100, 0, -50, 25], [0, 50, 50, 0]],
        axes={"value": {"minimum": 0, "maximum": 50}},
    )

    first, last, inside = _outlines(drawing, "polyline")
    (x, bottom), (y, top), (z, _top), (w, _bottom) = inside
    # From 100 to 0 it comes in halfway; from -50 to 25 two thirds of the way.
    assert first == [pytest.approx(p, abs=0.02) for p in [((x + y) / 2, top), (y, bottom)]]
    entry = (z + (w - z) * 2 / 3, bottom)
    assert last == [pytest.approx(p, abs=0.02) for p in [entry, (w, (top + bottom) / 2)]]


def test_an_area_beyond_the_end_of_its_axis_keeps_its_slope(tmp_path: Path) -> None:
    axes = {"value": {"minimum": 0, "maximum": 50}}
    drawing = _chart(tmp_path, type="area", series=[[100, 0], [50, 50]], axes=axes)

    cut, whole = _outlines(drawing, "polygon")
    (x, top), (y, _top), (_x, bottom), _corner = sorted(whole, key=lambda p: (p[1], p[0]))
    corners = {(round(px), round(py)) for px, py in cut}
    middle = round((x + y) / 2)
    assert corners == {
        (round(x), round(top)),
        (middle, round(top)),
        (round(y), round(bottom)),
        (round(x), round(bottom)),
    }


def test_a_stacked_area_stands_on_the_one_below(tmp_path: Path) -> None:
    drawing = _chart(tmp_path, type="area", grouping="stacked", series=[[10, 20], [30, 10]])

    lower, upper = _outlines(drawing, "polygon")
    assert upper[2:] == lower[1::-1]


@pytest.mark.parametrize(
    ("cell", "lines"),
    [
        ("10<br/>20", ["10", "20"]),
        ("10 20", ["10 20"]),
        ("10<br/><br/>20", ["10", "", "20"]),
        ("one<br/>two words", ["one", "two words"]),
    ],
)
def test_a_table_cell_keeps_its_line_breaks(  # Bug 246
    tmp_path: Path, cell: str, lines: list[str]
) -> None:
    box = "left:100px;top:100px;width:900px;height:600px"
    drawing = _native(tmp_path, f'<table style="{box}"><tr><td>{cell}</td></tr></table>')

    texts = list(drawing.iter("{*}text"))
    assert ["".join(text.itertext()).strip() for text in texts] == lines
    heights = [float(text.get("y", "")) for text in texts]
    assert heights == sorted(set(heights))


def _imported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prs: Any) -> list[dict[str, Any]]:
    from coscribe.tools.office.pptx import foreign_deck
    from coscribe.tools.office.pptx.engine import view_foreign

    prs.save(str(tmp_path / "in.pptx"))
    monkeypatch.setattr(view_foreign, "_pdf", lambda *_: None)
    elements: list[dict[str, Any]] = foreign_deck(tmp_path / "in.pptx", tmp_path)["slides"][0][
        "elements"
    ]
    return elements


@pytest.mark.parametrize("part", ["off", "ext"])
def test_a_title_can_take_only_its_place_or_its_size_from_the_layout(  # Bug 281
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, part: str
) -> None:
    from pptx import Presentation

    prs = Presentation()
    title = prs.slides.add_slide(prs.slide_layouts[5]).shapes.title
    title.text = "Report"
    x, y, w, h = title.left, title.top, title.width, title.height
    title.left, title.top, title.width, title.height = 100, 200, 3000000, 400000
    xfrm = title._element.spPr.find("{*}xfrm")
    xfrm.remove(xfrm.find(f"{{*}}{part}"))
    wide, high = prs.slide_width, prs.slide_height

    [element] = _imported(tmp_path, monkeypatch, prs)

    place, size = ((x, y), (3000000, 400000)) if part == "off" else ((100, 200), (w, h))
    assert element["box"] == [place[0] / wide, place[1] / high, size[0] / wide, size[1] / high]


@pytest.mark.parametrize(
    ("turn", "boxes"),
    [
        ({}, [(1, 2, 2, 1), (4, 3, 1, 1)]),
        ({"flipH": "1"}, [(3, 2, 2, 1), (1, 3, 1, 1)]),
        ({"flipV": "1"}, [(1, 3, 2, 1), (4, 2, 1, 1)]),
        ({"rot": "10800000"}, [(3, 3, 2, 1), (1, 2, 1, 1)]),
        ({"rot": "5400000"}, [(3, 1, 1, 2), (2, 4, 1, 1)]),
        ({"rot": "5400000", "flipH": "1"}, [(3, 3, 1, 2), (2, 1, 1, 1)]),
    ],
)
@pytest.mark.parametrize("nested", [False, True])
def test_a_shape_is_hit_where_its_turned_group_shows_it(  # Bug 215
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    turn: dict[str, str],
    boxes: list[tuple[int, int, int, int]],
    nested: bool,
) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(10), Inches(10)
    group = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_group_shape()
    inner = group.shapes.add_group_shape() if nested else group
    for place in ((1, 2, 2, 1), (4, 3, 1, 1)):
        inner.shapes.add_textbox(*(Inches(n) for n in place))
    for name, value in turn.items():
        group._element.grpSpPr.find("{*}xfrm").set(name, value)

    elements = _imported(tmp_path, monkeypatch, prs)

    found = [[round(share * 10, 3) for share in element["box"]] for element in elements]
    assert found == [[float(n) for n in box] for box in boxes]
