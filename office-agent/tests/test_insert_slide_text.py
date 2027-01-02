"""Adding a panel text box preserves the source, the group and the actual PowerPoint shapes."""

from pathlib import Path
from unittest.mock import patch

import pytest
from lxml import etree
from pptx import Presentation

from coscribe.tools.office.pptx import SlideChanged, save_slide, slide_parts, step_history
from coscribe.tools.office.pptx.engine import build_deck, local_edit
from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER, _parts, _writes

# A KPI and its caption on the model's second quarterly review slide.
_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
 font-family="Cambria" fill="#1E293B">
 <text id="title" x="64" y="118" font-size="40">Q3 经营分析</text>
 <g id="hero">
   <text x="64" y="300" font-size="132" fill="#B4342C">55.4%</text>
   <text x="64" y="340" font-size="22">Q3 目标达成率</text>
 </g>
 <desc id="notes">按季度比较</desc>
</svg>"""
_KEY = "new-" + "a" * 32


def _insert(deck: Path, words: str = "Text", style: str = "") -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    section = etree.fromstring(slide["source"].encode())
    box = etree.SubElement(
        section, "p", id=_KEY, style="left:660px;top:500px;width:600px;height:80px" + style
    )
    box.text = words
    return _request(deck, slide, section)


def _request(deck: Path, slide: dict, section: etree._Element) -> dict:
    return dict(
        source=etree.tostring(section, encoding="unicode"),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


def _only_first_slide(deck: Path, before: dict[str, bytes]) -> dict[str, bytes]:
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [p for p in after if before[p] != after[p]] == ["ppt/slides/slide1.xml"]
    return after


@pytest.mark.parametrize("words", ["Text", "本季 < 预期 & 上季度", "Sales & service"])
def test_insert_keeps_the_original_drawing_and_an_editable_box(tmp_path: Path, words: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original, prior = deck.read_bytes(), _parts(deck)
    request = _insert(deck, words)
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.svg"
    assert result["receipt"]["unverified"] == []
    svg = etree.parse(tmp_path / "pages/01.svg")
    assert svg.find(f'./{{*}}text[@id="{_KEY}"]').text == words
    assert svg.find('./{*}g[@id="hero"]') is not None
    assert not svg.findall(".//{*}foreignObject")
    after = _only_first_slide(deck, prior)
    slide = Presentation(deck).slides[0]
    box = slide.shapes[-1]
    assert box.name == _KEY and box.text == words
    assert (box.left, box.top, box.width) == (660 * 6350, 500 * 6350, 600 * 6350)
    assert box.text_frame.word_wrap
    assert box.text_frame.paragraphs[0].runs[0].font.size.pt == 14
    assert any(shape.name == "hero" for shape in slide.shapes)
    with pytest.raises(SlideChanged):
        save_slide(deck, 0, **request)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert _parts(deck) == after
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck)["ppt/slides/slide1.xml"] == after["ppt/slides/slide1.xml"]


def test_new_box_moves_recolours_and_accepts_new_words(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    save_slide(deck, 0, **_insert(deck))
    for old, new in [("Text", "Edited"), ("660px", "640px"), ("#000000", "#B4342C")]:
        slide = slide_parts(deck, 0, tmp_path, bind_objects=True)
        section = etree.fromstring(slide["source"].encode())
        box = section.find(f'./p[@id="{_KEY}"]')
        if old == "Text":
            box.text = new
        else:
            assert old in box.get("style")
            box.set("style", box.get("style").replace(old, new))
        result = save_slide(deck, 0, **_request(deck, slide, section))
        assert result["name"] == "01.svg"
    saved = Presentation(deck).slides[0].shapes[-1]
    assert saved.text == "Edited" and saved.left == 640 * 6350
    assert str(saved.text_frame.paragraphs[0].runs[0].font.color.rgb) == "B4342C"


@pytest.mark.parametrize("edits", [("bold",), ("size",), ("bold", "size"), ("size", "bold")])
def test_new_text_box_can_be_formatted_again_in_svg(tmp_path: Path, edits: tuple[str, ...]) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    added = save_slide(deck, 0, **_insert(deck, "Q3 Sales", ";font-size:32px"))
    assert added["name"] == "01.svg"
    history = [deck.read_bytes()]
    for edit in edits:
        opened = slide_parts(deck, 0, tmp_path, bind_objects=True)
        source = etree.fromstring(opened["source"].encode())
        paragraph = source.find(f'./p[@id="{_KEY}"]')
        if edit == "bold":
            paragraph.text = None
            first = etree.SubElement(paragraph, "b")
            first.text, first.tail = "Q3", " Sales"
        else:
            assert "font-size:32px" in paragraph.get("style")
            paragraph.set(
                "style", paragraph.get("style").replace("font-size:32px", "font-size:36px")
            )
        before = _parts(deck)
        saved = save_slide(deck, 0, **_request(deck, opened, source))
        assert saved["name"] == "01.svg"
        _only_first_slide(deck, before)
        history.append(deck.read_bytes())
    slide = Presentation(deck).slides[0]
    box = slide.shapes[-1]
    assert box.text == "Q3 Sales" and box.top == 500 * 6350
    assert any(s.name == "hero" for s in slide.shapes)
    runs = box.text_frame.paragraphs[0].runs
    if "bold" in edits:
        assert runs[0].text == "Q3" and runs[0].font.bold and not runs[-1].font.bold
    if "size" in edits:
        assert all(run.font.size.pt == 18 for run in runs)
    for previous in reversed(history[:-1]):
        step_history(deck, -1, resource_root=tmp_path)
        assert deck.read_bytes() == previous


@pytest.mark.parametrize(
    "words,selected,mark",
    [
        ("Q3 销售额", "Q3", "b"),
        ("Q3 Sales", "Sales", "i"),
        ("Q3 销售额", "销售额", "u"),
        ("Q3 销售额", "销售额", "span"),
    ],
)
def test_a_wrapping_box_keeps_the_script_and_character_styles(
    tmp_path: Path, words: str, selected: str, mark: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    save_slide(deck, 0, **_insert(deck, words))
    original = deck.read_bytes()
    opened = slide_parts(deck, 0, tmp_path, bind_objects=True)
    section = etree.fromstring(opened["source"].encode())
    box = section.find(f'./p[@id="{_KEY}"]')
    prefix, _, suffix = words.partition(selected)
    box.text = prefix
    piece = etree.SubElement(box, mark)
    piece.text, piece.tail = selected, suffix
    if mark == "span":
        piece.set("style", "color:#1C57C2")
    saved = save_slide(deck, 0, **_request(deck, opened, section))
    assert saved["name"] == "01.svg"
    shape = Presentation(deck).slides[0].shapes[-1]
    assert shape.text == words
    fonts = shape.text_frame.paragraphs[0].runs
    changed = next(run for run in fonts if run.text == selected)
    if mark == "span":
        assert str(changed.font.color.rgb) == "1C57C2"
    else:
        assert getattr(changed.font, {"b": "bold", "u": "underline", "i": "italic"}[mark])
    expected = "zh-CN" if not words.isascii() else "en-US"
    assert all(r._r.rPr.get("lang") == expected for r in fonts)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original


@pytest.mark.parametrize("words", ["2026 Q3", "新增说明", "营收 12%"])
def test_first_keystrokes_can_follow_insert_before_the_panel_reads_back(
    tmp_path: Path, words: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    request = _insert(deck)
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.svg"
    original = deck.read_bytes()
    prior = _parts(deck)
    # Before the editor reloads, notes still precede the new text and
    # its paragraph still relies on the section defaults.
    request["version"] = result["version"]
    request["source"] = request["source"].replace(">Text</p>", f">{words}</p>")
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.svg"
    _only_first_slide(deck, prior)
    slide = Presentation(deck).slides[0]
    assert slide.shapes[-1].text == words
    assert slide.shapes[-1].name == _KEY
    assert any(shape.name == "hero" for shape in slide.shapes)
    assert "按季度比较" in slide.notes_slide.notes_text_frame.text
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original


@pytest.mark.parametrize("field", ["title", "inserted", "width", "lang"])
def test_insert_and_typing_reject_unrequested_changes(tmp_path: Path, field: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    request = _insert(deck)
    if field in ("width", "lang"):
        request["version"] = save_slide(deck, 0, **request)["version"]
        request["source"] = request["source"].replace(">Text</p>", ">2026 Q3</p>")
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources

    def corrupt(texts, *args, **kwargs):
        if _writes(*args):
            capture = kwargs["before_save"]

            def changed(prs):
                box = prs.slides[0].shapes[-1]
                if field == "title":
                    prs.slides[0].shapes.title.text = "Unexpected"
                elif field == "inserted":
                    box.text = "Unexpected"
                elif field == "width":
                    box.width += 63500
                else:
                    box.element.xpath(".//a:rPr")[0].set("lang", "de-DE")
                capture(prs)

            kwargs["before_save"] = changed
        return compile_page(texts, *args, **kwargs)

    with patch.object(local_edit, "compile_sources", corrupt), pytest.raises(UnexpectedChange):
        save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("tail", [" 销售", " Sales"])
def test_bold_in_the_browser_after_sizing_a_new_box_keeps_the_svg(
    tmp_path: Path, tail: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    request = _insert(deck, "Q3" + tail)
    request["source"] = request["source"].replace("left:660px;top:500px", "left:96px;top:635px")
    assert save_slide(deck, 0, **request)["name"] == "01.svg"
    added = slide_parts(deck, 0, tmp_path, bind_objects=True)
    sized = save_slide(
        deck,
        0,
        version=added["version"],
        resource_root=tmp_path,
        removed_ids=[],
        source=added["source"].replace("font-size:28px", "font-size:36px"),
    )
    assert sized["name"] == "01.svg"
    opened = slide_parts(deck, 0, tmp_path, bind_objects=True)
    source = etree.fromstring(opened["source"].encode())
    box = source.find(f'./p[@id="{_KEY}"]')
    # The panel sends the fixed top again, exactly as a CSS pixel value.
    box.set(
        "style",
        ";".join("top:635px" if s.startswith("top:") else s for s in box.get("style").split(";")),
    )
    box.text = None
    first = etree.SubElement(box, "b")
    first.text, first.tail = "Q3", tail
    prior, parts = deck.read_bytes(), _parts(deck)
    saved = save_slide(deck, 0, **_request(deck, opened, source))
    assert saved["name"] == "01.svg"
    assert saved["receipt"]["collateral"] == []
    _only_first_slide(deck, parts)
    runs = Presentation(deck).slides[0].shapes[-1].text_frame.paragraphs[0].runs
    assert [(r.text, bool(r.font.bold)) for r in runs] == [("Q3", True), (tail, False)]
    final = deck.read_bytes()
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == prior
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == final
