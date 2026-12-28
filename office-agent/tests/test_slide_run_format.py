"""Local formatting of a selection in the model's recorded Q3 review."""

from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pytest
from coscribe_pptx.manifest import MANIFEST, read_manifest
from pptx import Presentation

from coscribe.tools.office.pptx import save_slide, slide_parts, step_history
from coscribe.tools.office.pptx.engine import build_deck, local_edit, svg_inline
from coscribe.tools.office.pptx.engine.history import slide_id
from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER, _parts, _writes

_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
 font-family="Microsoft YaHei, Arial">
  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
  <text id="title" x="64" y="96" font-family="SimSun, Cambria"
   font-size="72" fill="#1E293B">Q3 经营分析</text>
  <rect x="64" y="352" width="1152" height="1" fill="#D6DDE4"/>
  <g id="cover-stats">
    <text x="64" y="462" font-family="Cambria" font-size="64" fill="#1E293B">1,557.1</text>
    <text x="64" y="496" font-size="17" fill="#5A6B7B">Q3 销售额（万元）</text>
    <rect x="428" y="404" width="1" height="112" fill="#D6DDE4"/>
    <text x="472" y="462" font-family="Cambria" font-size="64" fill="#1E293B">595.9</text>
    <text x="472" y="496" font-size="17" fill="#5A6B7B">毛利（万元）· 毛利率 38.27%</text>
    <rect x="836" y="404" width="1" height="112" fill="#D6DDE4"/>
    <text id="cover-hit" x="880" y="462" font-family="Cambria"
     font-size="64" fill="#B4342C">55.4%</text>
    <text x="880" y="496" font-size="17" fill="#5A6B7B">目标达成率 · 缺口 1,252.9 万元</text>
  </g>
</svg>"""


def _save(deck: Path, old: str, new: str) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    assert slide["source"].count(old) == 1
    return save_slide(
        deck,
        0,
        source=slide["source"].replace(old, new),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


@pytest.mark.parametrize(
    ("word", "markup", "style"),
    [
        ("目标", "<b>目标</b>", "bold"),
        ("达成率", "<i>达成率</i>", "italic"),
        ("缺口", "<u>缺口</u>", "underline"),
        ("5.4", '<span style="color:#1754A1">5.4</span>', "color"),
        ("毛利率", "<b><i>毛利率</i></b>", "both"),
    ],
)
def test_selected_characters_keep_their_card_and_neighbour(
    tmp_path: Path, word: str, markup: str, style: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    initial, before = deck.read_bytes(), _parts(deck)
    result = _save(deck, word, markup)
    assert result["name"] == "01.svg"
    assert result["receipt"]["unverified"] == []
    page = ET.parse(tmp_path / "pages/01.svg")
    group = page.find('.//{*}g[@id="cover-stats"]')
    assert group is not None and group.findall(".//{*}tspan")
    card = next(s for s in Presentation(deck).slides[0].shapes if s.name == "cover-stats")
    target = next(s for s in card.shapes if s.has_text_frame and word in s.text)
    runs = target.text_frame.paragraphs[0].runs
    selected = next(r for r in runs if r.text == word)
    if style == "color":
        assert str(selected.font.color.rgb) == "1754A1"
    elif style == "both":
        assert selected.font.bold and selected.font.italic
    else:
        assert getattr(selected.font, style)
    assert len(runs) >= 2
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == initial
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


def test_two_selections_share_the_original_proofing_language_and_faces(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    for word, tagged in (("Q3 经营", "<b>Q3</b> 经营"), ("分析", "<u>分析</u>")):
        assert _save(deck, word, tagged)["name"] == "01.svg"
    title = next(s for s in Presentation(deck).slides[0].shapes if s.name == "title")
    first, middle, last = title.text_frame.paragraphs[0].runs
    assert first.text == "Q3" and first.font.bold
    assert middle.text == " 经营" and not middle.font.bold
    assert last.text == "分析" and last.font.underline
    for run in (first, middle, last):
        style = run._r.rPr
        assert style.get("lang") == "zh-CN"
        assert style.find("{*}ea").get("typeface") == "SimSun"


@pytest.mark.parametrize(
    ("old", "other"),
    [
        ('data-shared-script="1"', 'data-shared-script="0"'),
        ('font-weight="bold"', 'font-weight="normal"'),
        ("经营分析", "计划分析"),
        ("#B4342C", "#123456"),
    ],
)
def test_a_different_final_build_is_never_published(tmp_path: Path, old: str, other: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources

    def changed(texts, *args, **kwargs):
        name, svg = texts[0]
        if _writes(*args):
            assert old in svg
            svg = svg.replace(old, other)
        return compile_page([(name, svg)], *args, **kwargs)

    with patch.object(local_edit, "compile_sources", side_effect=changed):
        with pytest.raises(UnexpectedChange):
            _save(deck, "Q3 经营", "<b>Q3</b> 经营")
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("anchor,x", [("start", 64), ("middle", 640), ("end", 1216)])
def test_colour_only_keeps_the_exact_unsplit_title_frame(
    tmp_path: Path, anchor: str, x: int
) -> None:
    # The long heading from the model's product page. The two-letter
    # selection used to add eight EMUs despite the same displayed width.
    words = "Four products in a narrow band; margin spread is only 2.3 points"
    page = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
      font-family="Arial, Microsoft YaHei">
      <text id="title" x="{x}" y="128" text-anchor="{anchor}" font-size="36"
            fill="#1E293B">{words}</text>
      <text id="footer" x="64" y="624" font-size="20">Quarterly review</text>
    </svg>"""
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", _OTHER))
    original = deck.read_bytes()
    title = Presentation(deck).slides[0].shapes.title
    frame = (title.left, title.top, title.width, title.height)
    assert _save(deck, "Four", '<span style="color:#1969A9">Fo</span>ur')["name"] == "01.svg"
    saved = Presentation(deck).slides[0].shapes.title
    assert (saved.left, saved.top, saved.width, saved.height) == frame
    assert saved.text == words
    runs = saved.text_frame.paragraphs[0].runs
    assert str(runs[0].font.color.rgb) == "1969A9"
    assert str(runs[1].font.color.rgb) == "1E293B"
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original


@pytest.mark.parametrize("attr,value", [("font-weight", "700"), ("font-style", "italic")])
def test_format_bar_without_a_range_styles_only_its_object(
    tmp_path: Path, attr: str, value: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    initial, before = deck.read_bytes(), _parts(deck)
    shown = slide_parts(deck, 0, tmp_path, bind_objects=True)
    body = ET.fromstring(shown["source"])
    item = body.find('./p[@id="cover-hit"]')
    item.set("style", item.get("style") + f";{attr}:{value}")
    result = save_slide(
        deck,
        0,
        version=shown["version"],
        source=ET.tostring(body, encoding="unicode"),
        removed_ids=[],
        resource_root=tmp_path,
    )
    assert result["name"] == "01.svg" and not result["receipt"]["unverified"]
    shapes = Presentation(deck).slides[0].shapes
    group = next(s for s in shapes if s.name == "cover-stats")
    label = next(s for s in group.shapes if s.name == "cover-hit")
    run = label.text_frame.paragraphs[0].runs[0]
    assert run.text == "55.4%"
    assert run.font.bold if attr == "font-weight" else run.font.italic
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == initial


def test_whole_object_toggle_cannot_hide_a_change_in_spacing(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    shown = slide_parts(deck, 0, tmp_path, bind_objects=True)
    body = ET.fromstring(shown["source"])
    item = body.find('./p[@id="cover-hit"]')
    item.set("style", item.get("style") + ";font-weight:700;letter-spacing:4px")
    submitted = ET.tostring(body, encoding="unicode")

    page = tmp_path / "pages/01.svg"
    identity = slide_id(read_manifest(page.parent / MANIFEST), page.stem)
    assert svg_inline.project(page, identity, shown["source"], submitted, tmp_path, 1.5) is None
