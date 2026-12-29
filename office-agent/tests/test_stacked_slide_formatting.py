"""A two-line label from a model's Q3 cover has one frame and two paragraphs."""

from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation

from coscribe.tools.office.pptx import save_slide, slide_parts, step_history
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit import _deck
from .test_local_slide_edit import _OTHER, _parts

_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
 font-family="Microsoft YaHei, Arial">
  <text id="title" x="64" y="118" font-size="40">Q3 经营分析</text>
  <g id="insight">
    <rect x="64" y="180" width="420" height="224" fill="#F1F5F9"/>
    <text x="90" y="255" font-size="42">55.4%</text>
  </g>
  <rect x="64" y="580" width="1152" height="1" fill="#D6DDE4"/>
  <text x="64" y="626" font-size="17"
   fill="#5A6B7B">五区达成率区间 48.5%—62.6%，环比 Q2 降幅 16.5%—31.4%。</text>
  <text x="64" y="654" font-size="17" fill="#5A6B7B"
   >本季唯一正向信号：9 月毛利率升至 40.79%，毛利额 217.5 万元为三个月最高。</text>
  <text x="64" y="692" font-size="13" fill="#8A98A6">数据来源：Q3销售数据.xlsx</text>
  <desc id="notes">Q3 经营分析</desc>
</svg>"""


def _edit(deck: Path, change: str) -> dict:
    d = slide_parts(deck, 0, deck.parent, bind_objects=True)
    root = etree.fromstring(d["source"].encode())
    label = next(p for p in root.findall("p") if p.find("br") is not None)
    if change == "size":
        assert "font-size:25.6px" in label.get("style")
        label.set("style", label.get("style").replace("font-size:25.6px", "font-size:28px"))
    elif change == "bold":
        words = label.text
        lead = etree.Element("b")
        lead.text, lead.tail = words[:2], words[2:]
        label.text = None
        label.insert(0, lead)
    else:
        line_break = label.find("br")
        words = line_break.tail
        span = etree.Element("span", style="color:#1969A9")
        span.text, span.tail = words[:4], words[4:]
        line_break.tail = None
        line_break.addnext(span)
    return save_slide(
        deck,
        0,
        source=etree.tostring(root, encoding="unicode"),
        version=d["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


def _paragraphs(deck: Path) -> tuple:
    slide = Presentation(deck).slides[0]
    assert next(s for s in slide.shapes if s.name == "insight").shapes[1].text == "55.4%"
    shape = next(s for s in slide.shapes if s.has_text_frame and "五区" in s.text)
    return shape.text_frame.paragraphs


@pytest.mark.parametrize("change", ["bold", "tint", "size"])
def test_style_preserves_both_paragraphs_and_other_groups(tmp_path: Path, change: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original, before = deck.read_bytes(), _parts(deck)
    expected = [p.text for p in _paragraphs(deck)]
    assert len(expected) == 2
    saved = _edit(deck, change)
    assert saved["name"] == "01.svg"
    assert not saved["receipt"]["unverified"]
    after = _parts(deck)
    assert after.keys() == before.keys()
    assert [k for k in after if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    paras = _paragraphs(deck)
    assert [p.text for p in paras] == expected
    if change == "bold":
        assert paras[0].runs[0].text == "五区" and paras[0].runs[0].font.bold
        assert not paras[0].runs[1].font.bold and not paras[1].runs[0].font.bold
    elif change == "tint":
        assert paras[1].runs[0].text == "本季唯一"
        assert str(paras[1].runs[0].font.color.rgb) == "1969A9"
        assert str(paras[0].runs[0].font.color.rgb) == "5A6B7B"
    else:
        assert all(p.runs[0].font.size.pt == 14 for p in paras)
        assert all(round(p.line_spacing.pt / 14, 3) == 1.641 for p in paras)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck)["ppt/slides/slide1.xml"] == after["ppt/slides/slide1.xml"]


def test_split_number_keeps_the_original_script_of_its_line(tmp_path: Path) -> None:
    page = _PAGE.replace("五区达成率区间", "8 月少").replace("本季唯一正向信号", "五区")
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", _OTHER))
    before = _paragraphs(deck)
    original = deck.read_bytes()
    assert _edit(deck, "bold")["name"] == "01.svg"
    after = _paragraphs(deck)
    assert [p.text for p in after] == [p.text for p in before]
    assert after[0].runs[0].text == "8 " and after[0].runs[0].font.bold
    for run in after[0].runs:
        assert run.font.language_id == before[0].runs[0].font.language_id
        assert run._r.xpath("a:rPr/a:ea/@typeface") == before[0].runs[0]._r.xpath(
            "a:rPr/a:ea/@typeface"
        )
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original


def test_round_line_height_once_before_writing_svg(tmp_path: Path) -> None:
    page = _PAGE.replace('font-size="17"', 'font-size="16"').replace('y="654"', 'y="652"')
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", _OTHER))
    original = deck.read_bytes()
    data = slide_parts(deck, 0, tmp_path, bind_objects=True)
    source = data["source"].replace("font-size:24px", "font-size:26px")
    assert source != data["source"]
    saved = save_slide(
        deck,
        0,
        source=source,
        version=data["version"],
        resource_root=tmp_path,
        removed_ids=[],
    )
    assert saved["name"] == "01.svg"
    assert all(p.line_spacing.pt == 21.12 for p in _paragraphs(deck))
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original


@pytest.mark.parametrize("first,second", [("bold", "size"), ("size", "tint")])
def test_format_a_second_time_keeps_the_previous_edit(
    tmp_path: Path, first: str, second: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original = deck.read_bytes()
    assert _edit(deck, first)["name"] == "01.svg"
    previous = deck.read_bytes()
    assert _edit(deck, second)["name"] == "01.svg"
    lines = _paragraphs(deck)
    assert len(lines) == 2
    assert all(run.font.size.pt == 14 for p in lines for run in p.runs)
    if first == "bold":
        assert lines[0].runs[0].font.bold and not lines[1].runs[0].font.bold
    else:
        assert str(lines[1].runs[0].font.color.rgb) == "1969A9"
    for expected in (previous, original):
        step_history(deck, -1, resource_root=tmp_path)
        assert deck.read_bytes() == expected


@pytest.mark.parametrize("change", ["size", "bold"])
def test_the_same_letters_on_different_lines_cannot_pass(
    tmp_path: Path, change: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine import local_edit
    from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

    from .test_deck_edit_safety import _snapshot
    from .test_local_slide_edit import _writes

    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources

    def shift(texts, *args, **kwargs):
        if _writes(*args):
            name, svg = texts[0]
            source = etree.fromstring(svg.encode())
            last = source.find('.//{*}tspan[@data-paragraph-soft-break="0"]')
            prior = last.getprevious()
            end, start = (prior[-1], last[0]) if len(last) else (prior, last)
            end.text += start.text[0]
            start.text = start.text[1:]
            texts = [(name, etree.tostring(source, encoding="unicode"))]
        return compile_page(texts, *args, **kwargs)

    monkeypatch.setattr(local_edit, "compile_sources", shift)
    with pytest.raises(UnexpectedChange):
        _edit(deck, change)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("tag,attr", [("i", "italic"), ("u", "underline")])
def test_browser_selection_wraps_the_line_break(tmp_path: Path, tag: str, attr: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original = deck.read_bytes()
    before = _parts(deck)
    d = slide_parts(deck, 0, tmp_path, bind_objects=True)
    # Chromium puts the break inside the formatting element.
    source = d["source"].replace("%。<br/>本季", f"<{tag}>%。<br/>本季</{tag}>")
    assert source != d["source"]
    result = save_slide(
        deck, 0, source=source, version=d["version"], resource_root=tmp_path, removed_ids=[]
    )
    assert result["name"] == "01.svg"
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in after if after[k] != before[k]] == ["ppt/slides/slide1.xml"]
    first, last = _paragraphs(deck)
    assert first.runs[-1].text == "%。" and last.runs[0].text == "本季"
    for run in (first.runs[-1], last.runs[0]):
        assert getattr(run.font, attr)
    for run in (first.runs[0], last.runs[-1]):
        assert not getattr(run.font, attr)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
