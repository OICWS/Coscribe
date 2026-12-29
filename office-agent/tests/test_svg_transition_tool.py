"""A transition requested by a tool belongs to the generated slide, including after a rebuild."""

from pathlib import Path
from unittest.mock import patch

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation

from coscribe.tools.office.pptx import (
    SectionError,
    read_deck,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.edit_commit import DeckEdit
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER, _parts
from .tools.office.pptx.helpers import _tools_by_name

# A KPI group from the model's review, with speaker notes and a chart.
_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<text id="title" x="64" y="118" font-size="40">Sales</text>
<g id="insight"><rect x="64" y="186" width="320" height="238" fill="#EFF6FF"/>
<text x="80" y="300" font-size="46">55.4%</text></g>
<g id="month-chart" data-pptx-replace-with="chart"><metadata type="application/json">
{"x":520,"y":190,"width":620,"height":400,"type":"column",
"categories":["7 月","8 月","9 月"],
"series":[{"name":"销售额（万元）","values":[547.7,476.1,533.3]}]}
</metadata></g><desc id="notes">Q3 review</desc></svg>"""


def _call(deck: Path, name: str = "fade") -> dict:
    tool = _tools_by_name(deck.parent)["SetTransition"]
    return tool(path=deck.name, slide=1, transition=name, duration=0.8)


@pytest.mark.parametrize("effect", ["fade", "push", "morph"])
def test_transition_reopens_for_a_word_edit_and_survives_rebuild(
    tmp_path: Path, effect: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    original, before = deck.read_bytes(), _parts(deck)
    _call(deck, effect)
    assert read_deck(deck)["changed"] is False
    source = tmp_path / "pages/01.svg"
    svg = etree.parse(source)
    assert svg.getroot().get("data-transition") == effect
    assert svg.getroot().get("data-transition-ms") == "800"
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [key for key in before if before[key] != after[key]] == ["ppt/slides/slide1.xml"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    d = slide_parts(deck, 0, tmp_path, bind_objects=True)
    result = save_slide(
        deck,
        0,
        source=d["source"].replace(">Sales<", ">Costs<"),
        version=d["version"],
        removed_ids=[],
        resource_root=tmp_path,
    )
    assert result["name"] == "01.svg"
    staged = _parts(deck)["ppt/slides/slide1.xml"]
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck)["ppt/slides/slide1.xml"] == staged
    assert Presentation(deck).slides[0].shapes.title.text == "Costs"
    assert b'dur="800"' in staged
    assert b"insight" in staged


def test_none_removes_the_previous_transition_from_svg(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    _call(deck)
    _call(deck, "none")
    assert read_deck(deck)["changed"] is False
    assert "data-transition" not in (tmp_path / "pages/01.svg").read_text(encoding="utf-8")
    assert not Presentation(deck).slides[0].element.xpath(".//p:transition")


def test_a_transition_cannot_absorb_a_replaced_picture(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    Image.new("RGB", (96, 44), "orange").save(tmp_path / "pages/assets/photo.png")
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError):
        _call(deck)
    assert _snapshot(tmp_path) == before


def test_page_write_permission_must_still_hold_at_publication(tmp_path: Path) -> None:
    from coscribe.tools._workspace import WorkspaceScope
    from coscribe.tools.office.pptx.engine.build import DeckChangedError

    deck = _deck(tmp_path, ("01.svg", _PAGE))
    before = _snapshot(tmp_path)
    resolve = WorkspaceScope.resolve
    writes = 0

    def check(scope, path, **kwargs):
        nonlocal writes
        target = resolve(scope, path, **kwargs)
        if target == tmp_path / "pages/01.svg" and kwargs.get("write"):
            writes += 1
            if writes == 2:
                return tmp_path / "different.svg"
        return target

    with patch.object(WorkspaceScope, "resolve", check), pytest.raises(DeckChangedError):
        _call(deck)
    assert writes == 2 and _snapshot(tmp_path) == before


def test_unexpected_transition_bytes_leave_all_files_alone(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    original = _snapshot(tmp_path)
    prepare = DeckEdit.prepare

    def corrupt(edit, inputs, stage):
        report = prepare(edit, inputs, stage)
        changed = Presentation(stage)
        changed.slides[0].shapes.title.text = "unrequested"
        changed.save(stage)
        return report

    with patch.object(DeckEdit, "prepare", corrupt), pytest.raises(ValueError):
        _call(deck)
    assert _snapshot(tmp_path) == original


def test_repeating_an_effect_does_not_repack_or_add_history(tmp_path: Path) -> None:
    metadata = "<!--cover note--><?review key?>"
    deck = _deck(tmp_path, ("01.svg", _PAGE.replace("<text", metadata + "<text", 1)))
    assert _call(deck)["receipt"]["collateral"] == []
    assert metadata in (tmp_path / "pages/01.svg").read_text(encoding="utf-8")
    before = _snapshot(tmp_path)
    assert _call(deck)["receipt"]["collateral"] == []
    assert _snapshot(tmp_path) == before


def test_picture_replaced_after_a_tool_build_is_not_published(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    photo = tmp_path / "pages/assets/photo.png"
    initial = _snapshot(tmp_path)
    prepare = DeckEdit.prepare

    def swap(edit, inputs, stage):
        report = prepare(edit, inputs, stage)
        Image.new("RGB", (22, 22), "orange").save(photo)
        return report

    with patch.object(DeckEdit, "prepare", swap), pytest.raises(ValueError):
        _call(deck)
    initial[photo.relative_to(tmp_path)] = photo.read_bytes()
    assert _snapshot(tmp_path) == initial


def test_conversion_must_not_erase_the_transition_tool(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    _call(deck)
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


def test_transition_beside_a_section_photo_changes_only_the_target(tmp_path: Path) -> None:
    from .test_deck_sections import SECTION

    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.html", SECTION))
    original = deck.read_bytes()
    before = _parts(deck)
    _call(deck)
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [n for n in before if before[n] != after[n]] == ["ppt/slides/slide1.xml"]
    assert read_deck(deck)["changed"] is False
    assert (tmp_path / "pages/02.html").read_text(encoding="utf-8") == SECTION
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original


def test_late_section_photo_change_refuses_the_transition(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine import page_action

    from .test_deck_sections import SECTION

    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.html", SECTION))
    photo = tmp_path / "pages/assets/photo.png"
    initial = _snapshot(tmp_path)
    write = page_action._write_tool_output

    def replace(*args):
        result = write(*args)
        Image.new("RGB", (42, 23), "orange").save(photo)
        return result

    with patch.object(page_action, "_write_tool_output", replace), pytest.raises(ValueError):
        _call(deck)
    assert initial[photo.relative_to(tmp_path)] != photo.read_bytes()
    initial[photo.relative_to(tmp_path)] = photo.read_bytes()
    assert _snapshot(tmp_path) == initial


@pytest.mark.parametrize(
    "seconds,ms,speed",
    [(0.5004, 500, "fast"), (0.5006, 501, "med"), (1.5004, 1500, "med"), (1.5006, 1501, "slow")],
)
def test_transition_uses_the_same_millisecond_on_both_sides_of_a_speed_boundary(
    tmp_path: Path, seconds: float, ms: int, speed: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE))
    tool = _tools_by_name(tmp_path)["SetTransition"]
    tool(path=deck.name, slide=1, transition="fade", duration=seconds)
    pages = tmp_path / "pages"
    svg = etree.parse(pages / "01.svg").getroot()
    assert svg.get("data-transition-ms") == str(ms)
    for path in (deck, tmp_path / "rebuilt.pptx"):
        if path != deck:
            assert build_deck(pages, path, resource_root=tmp_path).ok
        node = Presentation(path).slides[0].element.xpath("./p:transition")[0]
        assert node.get("spd") == speed
        assert node.xpath('@*[local-name()="dur"]') == [str(ms)]


@pytest.mark.parametrize("changed", ["destination", "artwork"])
def test_edit_keeps_the_link_on_copied_template_artwork(tmp_path: Path, changed: str) -> None:
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from .test_deck_view_template import _build, _page, _template
    from .test_panel_receipts import _save

    template = tmp_path / "t.pptx"
    _template(template)
    source = Presentation(template)
    url = "https://example.com/quarterly-review"
    source.slides[0].shapes[-1].click_action.hyperlink.address = url
    source.save(template)
    deck = _build(tmp_path, _page('data-template-slide="1"'))
    before = deck.read_bytes()
    bind = PanelCheck.bind_section

    def redirect(check, *args, **kwargs):
        bind(check, *args, **kwargs)
        if changed == "destination":
            check.projection.shapes[0].click_action.hyperlink.address = "https://example.com/wrong"
        else:
            check.projection.shapes[0].left += 12700

    files = _snapshot(tmp_path)
    with (
        patch.object(PanelCheck, "bind_section", redirect),
        pytest.raises(SectionError, match="remove"),
    ):
        _save(deck)
    assert _snapshot(tmp_path) == files

    assert _save(deck)["receipt"]["collateral"] == []
    saved = Presentation(deck).slides[0]
    assert saved.shapes[-1].text == "Edited"
    assert [r.target_ref for r in saved.part.rels.values() if r.is_external] == [url]
    # Rebuilding later writes different ZIP timestamps, even for identical artwork.
    with patch("zipfile.time.localtime", return_value=(2007, 10, 10, 8, 9, 10, 2, 283, 0)):
        step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == before
