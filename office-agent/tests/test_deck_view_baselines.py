"""A converted SVG page's text stays where the page drew it, in the slide's picture and the editor.

Before its first edit a slide is shown as its SVG page; after it, as the section's drawing. The
editor draws the slide being typed in with the browser's own text and lines its first baseline up
with that drawing. So the drawing puts each converted text's first baseline where the page did
(the emitter placed the box from that baseline) and keeps the page's own line breaks.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.etree import ElementTree as ET

from coscribe.tools.office.pptx import slide_parts
from coscribe.tools.office.pptx.engine import build_deck, convert_page
from coscribe.tools.office.pptx.engine.section_view import section_drawing

_SVG_NS = "{http://www.w3.org/2000/svg}"
# Canvas px per px of the 1280-wide pages.
_SCALE = 1.5

PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
  font-family="Microsoft YaHei, Arial">
  <rect width="1280" height="720" fill="#F7F8FA"/>
  <text id="title" x="64" y="96" font-size="40" font-weight="bold"
    fill="#1E2A36">第三季度经营回顾</text>
  <text x="64" y="136" font-size="20" fill="#5B6B7B">营收同比增长 <tspan fill="#1A73E8"
    font-weight="bold">18.4%</tspan>，华东贡献最大</text>
  <g transform="translate(64 180)">
    <rect width="360" height="220" rx="12" fill="#FFFFFF"/>
    <text x="24" y="130" font-size="64" font-weight="bold" fill="#1A73E8"
      font-family="Arial">12.6</text>
    <text x="24" y="180" font-size="18" fill="#5B6B7B">较上季度 +2.1 亿<tspan x="24"
      dy="28">目标完成率 104%</tspan></text>
  </g>
  <text x="710" y="430" font-size="16" text-anchor="middle" fill="#5B6B7B">Q3</text>
  <text x="900" y="600" font-size="20" fill="#5B6B7B">完成 <tspan
    font-family="Microsoft YaHei">98</tspan> 项</text>
</svg>"""

# Each text's first line and its baseline on the page, in canvas px.
BASELINES = {
    "第三季度经营回顾": 96,
    "营收同比增长": 136,
    "12.6": 310,
    "较上季度 +2.1 亿": 360,
    "Q3": 430,
    "完成": 600,
}


def _lines(root: ET.Element) -> list[tuple[str, float]]:
    return [("".join(t.itertext()), float(t.get("y", "0"))) for t in root.iter(f"{_SVG_NS}text")]


def test_each_converted_text_keeps_its_first_baseline_in_the_drawing() -> None:
    source, _ = convert_page(PAGE)
    lines = _lines(section_drawing(source))
    for start, y in BASELINES.items():
        drawn = next(at for text, at in lines if text.startswith(start))
        assert abs(drawn - y * _SCALE) < 1, (start, drawn, y * _SCALE)


def test_each_converted_text_starts_where_the_page_started_it(tmp_path: Path) -> None:
    folder = tmp_path / "pages"
    folder.mkdir()
    page = PAGE.replace(
        "</svg>", '<text x="1200" y="700" font-size="14" text-anchor="end">7</text></svg>'
    )
    (folder / "01.svg").write_text(page, encoding="utf-8")
    deck = tmp_path / "deck.pptx"
    assert build_deck(folder, deck, resource_root=tmp_path).ok
    found = slide_parts(deck, 0, tmp_path)
    drawn = {
        "".join(t.itertext()): (float(t.get("x", "0")), t.get("text-anchor"))
        for t in section_drawing(found["source"]).iter(f"{_SVG_NS}text")
    }
    starts = {"第三季度经营回顾": 64, "12.6": 88, "目标完成率 104%": 88, "Q3": 710, "7": 1200}
    for text, x in starts.items():
        assert abs(drawn[text][0] - x * _SCALE) < 0.1, (text, drawn[text], x * _SCALE)
    assert (drawn["Q3"][1], drawn["7"][1]) == ("middle", "end")
    # The editor's own text moves as far from its box: 0.04 em, at most 2 px of the page.
    nudges = [p.get("nudge", 0) for p in found["parts"] if p["kind"] == "text"]
    assert (max(nudges), min(nudges)) == (3.0, -0.84)


def test_a_text_that_wraps_in_its_box_is_drawn_from_the_box() -> None:
    source = (
        '<section><p style="left:160px;top:140px;width:600px;height:90px">Own box</p></section>'
    )
    (line,) = section_drawing(source).iter(f"{_SVG_NS}text")
    assert float(line.get("x", "0")) == 160


def test_a_text_with_its_own_line_breaks_is_drawn_on_those_lines() -> None:
    source, _ = convert_page(PAGE)
    lines = dict(_lines(section_drawing(source)))
    assert "较上季度 +2.1 亿" in lines and "目标完成率 104%" in lines
    assert abs(lines["目标完成率 104%"] - (180 + 180 + 28) * _SCALE) < 1


def test_a_latin_run_inside_a_chinese_line_keeps_the_lines_faces() -> None:
    source, _ = convert_page(PAGE)
    run = re.search(r"<span[^>]*>18\.4%</span>", source)
    assert run is not None and "font-family" not in run.group(0)
    # A text whose own face differs keeps it, and so does a run that picks a face PowerPoint would
    # not take for it from the line's fonts.
    assert "font-family:Arial" in re.search(r"<p[^>]*>12\.6</p>", source).group(0)
    assert "font-family:Microsoft YaHei" in re.search(r"<span[^>]*>98</span>", source).group(0)


def test_the_editor_reads_each_texts_first_baseline(tmp_path: Path) -> None:
    folder = tmp_path / "pages"
    folder.mkdir()
    (folder / "01.svg").write_text(PAGE, encoding="utf-8")
    assert build_deck(folder, tmp_path / "deck.pptx", resource_root=tmp_path).ok
    parts = slide_parts(tmp_path / "deck.pptx", 0, tmp_path)["parts"]
    texts = [p for p in parts if p["kind"] == "text"]
    assert len(texts) == len(BASELINES)
    expected = sorted(y * _SCALE for y in BASELINES.values())
    assert sorted(round(p["baseline"]) for p in texts) == [round(y) for y in expected]
    assert all("baseline" not in p for p in parts if p["kind"] != "text")


def test_editor_receives_the_chinese_preview_lines(tmp_path: Path) -> None:
    folder = tmp_path / "pages"
    folder.mkdir()
    lines = ["研究笔记：行数不能反映质量，能读懂的代码", "今天就可以交付，明天也能快速修订。"]
    source = (
        '<section><p style="left:160px;top:562px;width:630px;height:118px;'
        'font-size:30px;font-family:SimSun,serif;color:#14375E">'
        + "".join(lines)
        + "</p></section>"
    )
    (folder / "01.html").write_text(source, encoding="utf-8")
    deck = tmp_path / "wrap.pptx"
    assert build_deck(folder, deck, resource_root=tmp_path).ok
    assert slide_parts(deck, 0, tmp_path)["parts"][0]["previewLines"] == lines
