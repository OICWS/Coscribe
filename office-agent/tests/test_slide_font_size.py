"""The font preset changes the size of the selected label and keeps its anchor."""

from pathlib import Path
from unittest.mock import patch

import pytest
from coscribe_pptx.verification import VerificationError
from lxml import etree
from pptx import Presentation

from coscribe.tools.office.pptx import save_slide, slide_parts, step_history
from coscribe.tools.office.pptx.engine import build_deck, local_edit
from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER, _parts, _writes

# The cover and a row of metrics from the model's Q3 review.
_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
 font-family="Microsoft YaHei, Arial">
  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
  <text id="title" x="64" y="96" font-family="SimSun, Cambria"
   font-size="72" fill="#1E293B">Q3 经营分析</text>
  <g id="cover-stats">
    <text x="64" y="462" font-family="Cambria" font-size="64" fill="#1E293B">1,557.1</text>
    <text x="64" y="496" font-size="17" fill="#5A6B7B">Q3 销售额（万元）</text>
    <rect x="428" y="404" width="1" height="112" fill="#D6DDE4"/>
    <text x="610" text-anchor="middle" y="462" font-size="64" fill="#1E293B">595.9</text>
    <text x="1216" text-anchor="end" y="462" font-size="64" fill="#B4342C">55.4%</text>
  </g>
</svg>"""


def _resize(deck: Path, label: str, size: float) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    section = etree.fromstring(slide["source"].encode())
    p = next(p for p in section.iter("p") if p.text == label)
    props = dict(pair.split(":", 1) for pair in p.get("style").split(";"))
    props["font-size"] = f"{size:g}px"
    p.set("style", ";".join(f"{k}:{v}" for k, v in props.items()))
    return save_slide(
        deck,
        0,
        source=etree.tostring(section, encoding="unicode"),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


def _shape(deck: Path, label: str):
    items = Presentation(deck).slides[0].shapes
    card = next(s for s in items if s.name == "cover-stats")
    return next(s for s in [*items, *card.shapes] if s.has_text_frame and s.text == label)


@pytest.mark.parametrize(
    ("label", "size", "anchor"),
    [
        ("Q3 经营分析", 103, 0),
        ("1,557.1", 84, 0),
        ("Q3 销售额（万元）", 28, 0),
        ("595.9", 80, 0.5),
        ("55.4%", 72, 1),
    ],
)
def test_font_size_preserves_the_anchor_the_file_and_the_neighbour(
    tmp_path: Path, label: str, size: int, anchor: float
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original, before = deck.read_bytes(), _parts(deck)
    old = _shape(deck, label)
    result = _resize(deck, label, size)
    assert result["name"] == "01.svg"
    assert result["receipt"]["unverified"] == []
    new = _shape(deck, label)
    assert new.text_frame.paragraphs[0].runs[0].font.size.pt == size / 2
    assert new.top == pytest.approx(old.top, abs=120)
    assert new.left + new.width * anchor == pytest.approx(old.left + old.width * anchor, abs=120)
    assert new.width != old.width and new.height != old.height
    page = etree.parse(tmp_path / "pages/01.svg")
    assert page.find('.//{*}g[@id="cover-stats"]') is not None
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


@pytest.mark.parametrize("wrong", ["size", "width", "drift", "other"])
def test_a_different_final_font_or_frame_is_refused(tmp_path: Path, wrong: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources

    def changed(texts, *args, **kwargs):
        if _writes(*args):
            capture = kwargs["before_save"]

            def modify(prs):
                shape = prs.slides[0].shapes.title
                if wrong == "size":
                    shape.text_frame.paragraphs[0].runs[0].font.size = 300000
                elif wrong == "width":
                    shape.width += 28000
                elif wrong == "drift":
                    shape.width += 1588  # A quarter of a pixel on this canvas.
                else:
                    shape.text_frame.paragraphs[0].runs[0].font.italic = True
                capture(prs)

            kwargs["before_save"] = modify
        return compile_page(texts, *args, **kwargs)

    with patch.object(local_edit, "compile_sources", side_effect=changed):
        with pytest.raises(UnexpectedChange):
            _resize(deck, "Q3 经营分析", 80)
    assert _snapshot(tmp_path) == before


def test_size_only_accepts_one_plain_label_and_a_positive_pixel_size() -> None:
    from coscribe.tools.office.pptx.engine import svg_size

    def pair(size: str, *, extra: str = "", name: str = "p", text: str = "Q3 销售额"):
        base = "left:64px;top:118px;width:680px;height:71px"
        element = f'<{name} style="{base};font-size:{size}{extra}">{text}</{name}>'
        return etree.fromstring(f"<section>{element}</section>".encode())

    small = svg_size._requested(pair("40px"), pair("1px"))
    assert small and small[-1] == 1
    for other in (
        pair("0px"),
        pair("9" * 400 + "px"),
        pair("45pt"),
        pair("44px", extra=";color:#A73B21"),
        pair("44px", name="x-shape"),
        pair("44px", text="Q4 销售额"),
    ):
        assert svg_size._requested(pair("40px"), other) is None


@pytest.mark.parametrize("field", ["left", "top", "font-family"])
def test_a_size_change_must_reproduce_both_coordinates_and_the_typeface(
    tmp_path: Path, field: str
) -> None:
    from coscribe.tools.office.pptx.engine import object_ids, svg_size

    page = tmp_path / "01.svg"
    page.write_text(_PAGE, encoding="utf-8")
    convert = svg_size.convert_page
    original, _ = convert(_PAGE, svg_dir=tmp_path, resource_root=tmp_path)
    source, _ = object_ids.identify(original, "page-1")
    resized = source.replace("font-size:108px", "font-size:103px")
    request = (page, "page-1", source, resized, tmp_path, 1.5)
    result = svg_size.project(*request)
    assert result is not None and result.scale == 1.5
    assert result.changes[0].is_text

    samples = 0

    def displaced(*args, **kwargs):
        nonlocal samples
        rendered, notes = convert(*args, **kwargs)
        root = etree.fromstring(rendered.encode())
        title = root.find('p[@id="title"]')
        css = dict(item.split(":", 1) for item in title.get("style").split(";"))
        # Only change the second, final measurement, after baseline compensation.
        if samples:
            css[field] = "Arial" if field == "font-family" else f"{float(css[field][:-2]) + 0.25}px"
        samples += 1
        title.set("style", ";".join(f"{key}:{value}" for key, value in css.items()))
        return etree.tostring(root, encoding="unicode"), notes

    with patch.object(svg_size, "convert_page", displaced):
        assert svg_size.project(*request) is None
    assert samples == 2


def test_never_round_a_size_the_file_cannot_hold(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine import svg_size

    slide = Presentation(_deck(tmp_path, ("01.svg", _PAGE))).slides[0]
    title = slide.shapes.title._element
    frame = (64.0, 96.0, 320.0, 100.0)
    change = svg_size.Sized("title", frame, frame, is_text=True, size=80.01)
    before = etree.tostring(title)
    # 80.01 panel pixels here is 40.005 pt. A run stores hundredths of a point.
    with pytest.raises(VerificationError, match="imprecise text size"):
        svg_size.apply(title, change, 6350)
    assert etree.tostring(title) == before
