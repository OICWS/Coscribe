"""Delete only the named object without renumbering its neighbours."""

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

# Excerpt of the second slide in the model's Chinese quarterly review.
_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
 font-family="Microsoft YaHei, Arial">
  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
  <text x="64" y="62" font-size="17" fill="#8A98A6">Q3 2026 经营分析</text>
  <text id="title" x="64" y="118" font-family="SimSun, Cambria"
   font-size="40" fill="#1E293B">缺口 1,252.9 万元，是规模下滑叠着结构失衡</text>
  <rect x="64" y="136" width="96" height="3" fill="#2B6CB0"/>
  <g id="hero">
    <text x="64" y="300" font-family="Cambria" font-size="132" fill="#B4342C">55.4%</text>
    <text x="64" y="340" font-size="22" fill="#1E293B">Q3 目标达成率</text>
    <text x="64" y="372" font-size="17" fill="#5A6B7B"><tspan
     x="64">实际 1,557.1 万元 / 目标 2,810 万元</tspan><tspan
     x="64" dy="24" data-paragraph-soft-break="0"
     >毛利 595.9 万元，毛利率 38.27%</tspan></text>
  </g>
  <desc id="notes">按季度比较</desc>
</svg>"""


def _remove(deck: Path, label: str, *, wrong_id: bool = False) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    source = etree.fromstring(slide["source"].encode())
    target = next(n for n in source if label in (n.text, n.tag, n.get("id")))
    removed = target.get("id")
    source.remove(target)
    return save_slide(
        deck,
        0,
        source=etree.tostring(source, encoding="unicode"),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=["missing" if wrong_id else removed],
    )


def _shapes(deck: Path) -> list[tuple[str, str]]:
    root = Presentation(deck).slides[0].element
    return [(p.get("id"), p.get("name")) for p in root.iterfind(".//{*}cNvPr")]


@pytest.mark.parametrize(
    "label", ["Q3 2026 经营分析", "title", "x-shape", "55.4%", "Q3 目标达成率"]
)
def test_remove_one_object_keeps_the_other_shapes_named_and_numbered(
    tmp_path: Path, label: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original, before, shapes = deck.read_bytes(), _parts(deck), _shapes(deck)
    result = _remove(deck, label)
    assert result["name"] == "01.svg"
    assert result["receipt"]["unverified"] == []
    remaining = _shapes(deck)
    assert len(shapes) == len(remaining) + 1
    assert [p for p in shapes if p in remaining] == remaining
    assert any(name == "hero" for _, name in remaining)
    svg = etree.parse(tmp_path / "pages/01.svg")
    assert svg.find('.//{*}g[@id="hero"]') is not None
    if label == "title":
        assert svg.find('.//{*}text[@id="title"]') is None
    elif label == "x-shape":
        assert len(svg.findall(".//{*}rect")) == 1
    else:
        assert label not in svg.getroot().itertext()
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert _parts(deck) == after
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    rebuilt = _parts(deck)
    assert rebuilt.keys() == after.keys()
    # An explicit authoring build chooses theme fonts again. Only deleting
    # the deck's last title removes SimSun from the theme in this sample.
    if label == "title":
        theme = "ppt/theme/theme1.xml"
        assert b"SimSun" in after[theme] and b"SimSun" not in rebuilt[theme]
        assert [k for k in rebuilt if rebuilt[k] != after[k]] == [theme]
    else:
        assert rebuilt == after


def test_removing_more_than_one_label_over_successive_saves_keeps_the_ids(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _shapes(deck)
    assert _remove(deck, "55.4%")["name"] == "01.svg"
    assert _remove(deck, "Q3 2026 经营分析")["name"] == "01.svg"
    after = _shapes(deck)
    assert len(before) == len(after) + 2
    assert [p for p in before if p in after] == after


def test_an_incorrect_deletion_or_a_renumbered_sibling_cannot_be_saved(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    with pytest.raises(SlideChanged):
        _remove(deck, "55.4%", wrong_id=True)
    assert _snapshot(tmp_path) == before
    compile_page = local_edit.compile_sources

    def changed(texts, *args, **kwargs):
        if _writes(*args):
            capture = kwargs["before_save"]

            def renumber(prs):
                title = prs.slides[0].shapes.title
                title.element.find(".//{*}cNvPr").set("id", "913")
                capture(prs)

            kwargs["before_save"] = renumber
        return compile_page(texts, *args, **kwargs)

    with patch.object(local_edit, "compile_sources", side_effect=changed):
        with pytest.raises(UnexpectedChange):
            _remove(deck, "55.4%")
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("label", ["Q3 2026 经营分析", "55.4%"])
def test_panel_dom_removal_keeps_sibling_whitespace_and_group(tmp_path: Path, label: str) -> None:
    from xml.dom.minidom import parseString

    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original, before = deck.read_bytes(), _parts(deck)
    seen = slide_parts(deck, 0, tmp_path, bind_objects=True)
    with parseString(seen["source"]) as dom:
        root = dom.documentElement
        target = next(
            node
            for node in root.getElementsByTagName("p")
            if node.firstChild and node.firstChild.nodeValue == label
        )
        sibling = target.nextSibling
        assert sibling is not None and sibling.nodeValue.isspace()
        removed = target.getAttribute("id")
        root.removeChild(target)
        assert sibling.parentNode == root
        text = root.toxml()
    result = save_slide(
        deck, 0, source=text, version=seen["version"], resource_root=tmp_path, removed_ids=[removed]
    )
    assert result["name"] == "01.svg"
    assert label not in (tmp_path / "pages/01.svg").read_text(encoding="utf-8")
    assert any(name == "hero" for _, name in _shapes(deck))
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
