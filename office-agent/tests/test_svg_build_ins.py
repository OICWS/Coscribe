"""The tool and the SVG must agree on target identity, sequence and paragraph builds."""

import json
from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation

from coscribe.tools.office.pptx import (
    SectionError,
    read_deck,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER, _parts
from .tools.office.pptx.helpers import _tools_by_name

_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
 <text id="title" x="64" y="118" font-size="40">Sales</text>
 <g id="hero">
  <text x="64" y="300" font-family="Cambria" font-size="132" fill="#B4342C">55.4%</text>
  <text x="64" y="340" font-size="22" fill="#1E293B">Q3 目标达成率</text>
 </g>
 <text id="caption" x="64" y="400" font-size="17" fill="#5A6B7B"><tspan
     x="64">实际 1,557.1 万元</tspan><tspan
     x="64" dy="24" data-paragraph-soft-break="0"
     >毛利率 38.27%</tspan></text>
 <desc id="notes">按季度比较</desc>
</svg>"""


def _timing(path: Path) -> bytes:
    slide = Presentation(path).slides[0]
    (timing,) = slide.element.xpath("./p:timing")
    return etree.tostring(timing, method="c14n")


@pytest.mark.parametrize("index,paragraphs", [(0, False), (1, False), (2, True)])
def test_a_figure_or_its_group_can_build_in_and_be_edited(
    tmp_path: Path, index: int, paragraphs: bool
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before, original = _parts(deck), deck.read_bytes()
    tool = _tools_by_name(tmp_path)["AddAnimation"]
    tool(
        path=deck.name,
        slide=1,
        shape_index=index,
        animation="fade",
        duration=0.7,
        by_paragraph=paragraphs,
    )
    assert not read_deck(deck)["changed"]
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    svg = etree.parse(tmp_path / "pages/01.svg")
    builds = json.loads(svg.getroot().get("data-build-ins"))
    assert builds[0]["name"] == ["title", "hero", "caption"][index]
    timing = _timing(deck)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert _timing(deck) == timing
    page = slide_parts(deck, 0, tmp_path, bind_objects=True)
    data = page["source"].replace(">Sales<", ">Costs<")
    result = save_slide(
        deck, 0, source=data, version=page["version"], resource_root=tmp_path, removed_ids=[]
    )
    assert result["name"] == "01.svg"
    assert _timing(deck) == timing
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _timing(deck) == timing


def test_repeated_effects_keep_click_order_and_readback(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    tool = _tools_by_name(tmp_path)["AddAnimation"]
    tool(path=deck.name, slide=1, shape_index=1, animation="fade")
    tool(
        path=deck.name,
        slide=1,
        shape_index=0,
        animation="fly-in",
        delay=0.2,
        trigger="with-previous",
    )
    tool(path=deck.name, slide=1, shape_index=1, animation="exit-fade", trigger="after-previous")
    assert not read_deck(deck)["changed"]
    svg = etree.parse(tmp_path / "pages/01.svg")
    assert [item["name"] for item in json.loads(svg.getroot().get("data-build-ins"))] == [
        "hero",
        "title",
        "hero",
    ]
    timing = _timing(deck)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _timing(deck) == timing


def test_reused_number_does_not_retarget_an_animation(tmp_path: Path) -> None:
    folder = tmp_path / "pages"
    folder.mkdir()
    bad = [
        {
            "shape": 2,
            "name": "old-title",
            "animation": "fade",
            "duration_ms": 500,
            "trigger": "on-click",
            "delay_ms": 0,
            "by_paragraph": False,
        }
    ]
    svg = etree.fromstring(_PAGE.encode())
    svg.set("data-build-ins", json.dumps(bad))
    (folder / "01.svg").write_bytes(etree.tostring(svg))
    report = build_deck(folder, tmp_path / "deck.pptx", resource_root=tmp_path)
    assert not report.ok and any("build-in" in e for e in report.pages[0].errors)


def test_conversion_must_not_erase_the_build_ins(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    _tools_by_name(tmp_path)["AddAnimation"](
        path=deck.name, slide=1, shape_index=0, animation="fade", duration=0.7
    )
    state = slide_parts(deck, 0, tmp_path, bind_objects=True)
    source = etree.fromstring(state["source"].encode())
    title = source.find('p[@id="title"]')
    title.text = "Edited"
    title.set("style", title.get("style").replace("60px", "58px"))
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError, match="remove"):
        save_slide(
            deck,
            0,
            source=etree.tostring(source, encoding="unicode"),
            version=state["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("change", ["target", "version", "bytes"])
def test_animation_rechecks_the_original_file_after_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    from io import BytesIO

    from coscribe.tools.office.pptx.engine import page_action
    from coscribe.tools.office.pptx.engine.build import DeckChangedError

    deck = _deck(tmp_path, ("01.svg", _PAGE))
    before = _snapshot(tmp_path)
    authorised = page_action._authorised
    calls = 0

    def check(edit, folder, page):
        nonlocal calls
        calls += 1
        if calls == 2:
            if change == "target":
                edit.resolve = lambda: None
            elif change == "version":
                edit.evidence["base"] = {}
            else:
                edit.original = BytesIO(b"different file")
        authorised(edit, folder, page)

    monkeypatch.setattr(page_action, "_authorised", check)
    with pytest.raises(DeckChangedError):
        _tools_by_name(tmp_path)["AddAnimation"](
            path=deck.name, slide=1, shape_index=0, animation="fade"
        )
    assert calls == 2 and _snapshot(tmp_path) == before


@pytest.mark.parametrize("member", ["ppt/slides/slide2.xml", "ppt/extra.xml"])
def test_animation_cannot_change_another_part_of_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, member: str
) -> None:
    from coscribe.tools.office.pptx.engine import page_action
    from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)

    class AlteredPackage(page_action.ZipFile):
        def writestr(self, target, data, *args, **kwargs):
            if target.filename == "ppt/slides/slide2.xml":
                if member == target.filename:
                    data += b" "
                else:
                    super().writestr(member, b"<extra/>")
            super().writestr(target, data, *args, **kwargs)

    monkeypatch.setattr(page_action, "ZipFile", AlteredPackage)
    with pytest.raises(UnexpectedChange, match="unexpected package change"):
        _tools_by_name(tmp_path)["AddAnimation"](
            path=deck.name, slide=1, shape_index=1, animation="fade"
        )
    assert _snapshot(tmp_path) == before


def test_first_panel_edit_of_an_unnamed_animation_target(tmp_path: Path) -> None:
    page = _PAGE.replace(' id="title"', "")
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", _OTHER))
    add = _tools_by_name(tmp_path)["AddAnimation"]
    add(path=deck.name, slide=1, shape_index=0, animation="fade")
    timing, original, before = _timing(deck), deck.read_bytes(), _parts(deck)
    data = slide_parts(deck, 0, tmp_path, bind_objects=True)
    source = data["source"].replace(">Sales<", ">Costs<")
    assert source != data["source"]
    result = save_slide(
        deck, 0, source=source, version=data["version"], resource_root=tmp_path, removed_ids=[]
    )
    assert result["name"] == "01.svg"
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k, v in before.items() if after[k] != v] == ["ppt/slides/slide1.xml"]
    assert _timing(deck) == timing
    fresh = Presentation(deck).slides[0].shapes[0]
    assert fresh.text == "Costs"
    step = json.loads(etree.parse(tmp_path / "pages/01.svg").getroot().get("data-build-ins"))[0]
    assert (step["name"], step["shape"]) == (fresh.name, fresh.shape_id)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _timing(deck) == timing
    assert _parts(deck)["ppt/slides/slide1.xml"] == after["ppt/slides/slide1.xml"]
