from pathlib import Path
from typing import Any

import pytest

from tests.libreoffice_probe import convert_with_libreoffice

from .helpers import (
    _P_NS,
    _libreoffice_actually_works,
    _tools_by_name,
)


def test_add_pptx_animation_fade_is_structurally_present(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")

    prs = Presentation(tmp_path / "deck.pptx")
    title_id = prs.slides[0].shapes.title.shape_id
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    assert timing is not None
    matches = [
        cTn
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.get("presetID") == "10" and cTn.get("presetSubtype") == "0"
    ]
    assert len(matches) == 1
    sp_tgt = matches[0].find(f".//{{{_P_NS}}}spTgt")
    assert sp_tgt.get("spid") == str(title_id)
    assert matches[0].find(f".//{{{_P_NS}}}animEffect") is not None


def test_add_pptx_animation_fly_in_is_structurally_present(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=1, animation="fly-in")

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    matches = [
        cTn
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.get("presetID") == "2" and cTn.get("presetSubtype") == "4"
    ]
    assert len(matches) == 1
    anim_elements = matches[0].findall(f".//{{{_P_NS}}}anim")
    assert len(anim_elements) == 2


def test_add_pptx_animation_default_trigger_uses_click_effect_node_type(tmp_path: Path) -> None:
    """Regression test for a real, evidence-backed bug found while
    researching trigger-mode support: nodeType on the presetID-bearing
    <p:cTn> encodes which Animation Pane Start mode a row uses
    (on-click -> "clickEffect", with-previous -> "withEffect",
    after-previous -> "afterEffect" -- cross-checked against
    hugohe3/ppt-master's pptx_animations.py, which always overwrites this
    attribute at row-instantiation time based on the caller's actual
    trigger). This file's own previous hardcoded "afterEffect" (itself a
    prior "fix" from "clickEffect", see git history) was wrong for the
    on-click-only trigger this tool exposed at the time -- the default
    `trigger="on-click"` must produce "clickEffect", not "afterEffect"."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    matches = [
        cTn
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.get("presetID") == "10" and cTn.get("presetSubtype") == "0"
    ]
    assert matches[0].get("nodeType") == "clickEffect"


@pytest.mark.parametrize(
    ("animation", "preset_id", "preset_subtype", "preset_class", "child_tag"),
    [
        ("exit-fade", "10", "0", "exit", "animEffect"),
        ("exit-fly", "2", "4", "exit", "anim"),
        ("emphasis-grow", "6", "0", "emph", "animScale"),
        ("emphasis-spin", "8", "0", "emph", "animRot"),
    ],
)
def test_add_pptx_animation_new_effect_types_are_structurally_present(
    tmp_path: Path,
    animation: str,
    preset_id: str,
    preset_subtype: str,
    preset_class: str,
    child_tag: str,
) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation=animation)

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    matches = [
        cTn
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.get("presetID") == preset_id and cTn.get("presetSubtype") == preset_subtype
    ]
    assert len(matches) == 1
    assert matches[0].get("presetClass") == preset_class
    assert matches[0].find(f".//{{{_P_NS}}}{child_tag}") is not None


def test_add_pptx_animation_exit_fade_and_entrance_fade_are_distinguishable(
    tmp_path: Path,
) -> None:
    """Regression test for the real disambiguation bug fixed alongside
    the new effect types: exit-fade and fade share the exact same
    presetID/presetSubtype in real PowerPoint XML (both 10/0) -- only
    presetClass ("exit" vs "entr") tells them apart. Adding exit-fade to
    one shape and fade to another on the same slide must produce two
    genuinely distinct rows, not one row two overlapping readback checks
    both accept."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=1, animation="exit-fade")

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    same_ids = [
        cTn
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.get("presetID") == "10" and cTn.get("presetSubtype") == "0"
    ]
    assert len(same_ids) == 2
    assert {cTn.get("presetClass") for cTn in same_ids} == {"entr", "exit"}


def test_add_pptx_animation_two_calls_produce_unique_ids(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=1, animation="fly-in")

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    ids = [cTn.get("id") for cTn in timing.iter(f"{{{_P_NS}}}cTn")]
    assert len(ids) == len(set(ids))

    # Both click groups must sit directly under mainSeq's childTnLst.
    main_ctn = timing.find(f".//{{{_P_NS}}}cTn[@nodeType='mainSeq']")
    click_groups = main_ctn.find(f"{{{_P_NS}}}childTnLst").findall(f"{{{_P_NS}}}par")
    assert len(click_groups) == 2


def test_add_pptx_animation_with_previous_chains_into_the_same_group(tmp_path: Path) -> None:
    """with-previous/after-previous append into the LAST existing group
    on the slide as one more step, rather than starting a new top-level
    click group -- the whole point of auto-play is that the presenter
    doesn't click again for these."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=1, animation="fly-in", trigger="with-previous"
    )

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    main_ctn = timing.find(f".//{{{_P_NS}}}cTn[@nodeType='mainSeq']")
    groups = main_ctn.find(f"{{{_P_NS}}}childTnLst").findall(f"{{{_P_NS}}}par")
    assert len(groups) == 1
    group_ctn = groups[0].find(f"{{{_P_NS}}}cTn")
    steps = group_ctn.find(f"{{{_P_NS}}}childTnLst").findall(f"{{{_P_NS}}}par")
    assert len(steps) == 2


def test_add_pptx_animation_with_previous_starts_at_same_time_as_previous_step(
    tmp_path: Path,
) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=1, animation="fly-in", trigger="with-previous"
    )

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    group_path = (
        f".//{{{_P_NS}}}cTn[@nodeType='mainSeq']"
        f"/{{{_P_NS}}}childTnLst/{{{_P_NS}}}par/{{{_P_NS}}}cTn"
    )
    group_ctn = timing.find(group_path)
    steps = group_ctn.find(f"{{{_P_NS}}}childTnLst").findall(f"{{{_P_NS}}}par")
    delays = [
        step.find(f"{{{_P_NS}}}cTn/{{{_P_NS}}}stCondLst/{{{_P_NS}}}cond").get("delay")
        for step in steps
    ]
    assert delays == ["0", "0"]


def test_add_pptx_animation_after_previous_starts_once_previous_duration_elapses(
    tmp_path: Path,
) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade", duration=0.4)
    tools["AddAnimation"](
        path="deck.pptx",
        slide=1,
        shape_index=1,
        animation="emphasis-grow",
        duration=0.3,
        trigger="after-previous",
        delay=0.1,
    )

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    group_path = (
        f".//{{{_P_NS}}}cTn[@nodeType='mainSeq']"
        f"/{{{_P_NS}}}childTnLst/{{{_P_NS}}}par/{{{_P_NS}}}cTn"
    )
    group_ctn = timing.find(group_path)
    steps = group_ctn.find(f"{{{_P_NS}}}childTnLst").findall(f"{{{_P_NS}}}par")
    second_cond = steps[1].find(f"{{{_P_NS}}}cTn/{{{_P_NS}}}stCondLst/{{{_P_NS}}}cond")
    # previous (fade) starts at 0, lasts 400ms; +100ms extra delay = 500ms.
    assert second_cond.get("delay") == "500"


def test_add_pptx_animation_after_previous_with_no_existing_animation_auto_anchors(
    tmp_path: Path,
) -> None:
    """The very first animation on a slide still plays even when its own
    Start mode is "After Previous" -- matching real PowerPoint, where
    there's nothing to wait for, so it starts on slide entry instead of
    needing a click."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=0, animation="fade", trigger="after-previous"
    )

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    main_ctn = timing.find(f".//{{{_P_NS}}}cTn[@nodeType='mainSeq']")
    groups = main_ctn.find(f"{{{_P_NS}}}childTnLst").findall(f"{{{_P_NS}}}par")
    assert len(groups) == 1
    conds = groups[0].find(f"{{{_P_NS}}}cTn/{{{_P_NS}}}stCondLst").findall(f"{{{_P_NS}}}cond")
    assert [cond.get("delay") for cond in conds] == ["indefinite", "0"]
    assert conds[1].get("evt") == "onBegin"

    row = groups[0].find(f".//{{{_P_NS}}}cTn[@presetID]")
    assert row.get("nodeType") == "afterEffect"


def test_add_pptx_animation_rejects_unknown_trigger(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="Unknown trigger"):
        tools["AddAnimation"](
            path="deck.pptx", slide=1, shape_index=0, animation="fade", trigger="bogus"
        )


def test_add_pptx_animation_by_paragraph_targets_each_non_empty_paragraph(
    tmp_path: Path,
) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- one\n- two\n- three")

    result = tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=1, animation="fade", by_paragraph=True
    )
    assert result["paragraph_count"] == 3

    prs = Presentation(tmp_path / "deck.pptx")
    body_id = list(prs.slides[0].shapes)[1].shape_id
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    p_indexes = set()
    for cTn in timing.iter(f"{{{_P_NS}}}cTn"):
        if cTn.get("presetID") != "10" or cTn.get("presetClass") != "entr":
            continue
        sp_tgt = cTn.find(f".//{{{_P_NS}}}spTgt")
        if sp_tgt is None or sp_tgt.get("spid") != str(body_id):
            continue
        p_rg = sp_tgt.find(f"{{{_P_NS}}}txEl/{{{_P_NS}}}pRg")
        if p_rg is not None:
            p_indexes.add(int(p_rg.get("st")))
    assert p_indexes == {0, 1, 2}


def test_add_pptx_animation_by_paragraph_adds_one_bldp_entry(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- one\n- two")
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=1, animation="fade", by_paragraph=True
    )

    prs = Presentation(tmp_path / "deck.pptx")
    body_id = list(prs.slides[0].shapes)[1].shape_id
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    bld_p = timing.find(f"{{{_P_NS}}}bldLst").findall(f"{{{_P_NS}}}bldP")
    assert len(bld_p) == 1
    assert bld_p[0].get("spid") == str(body_id)
    assert bld_p[0].get("build") == "p"


def test_add_pptx_animation_by_paragraph_rejects_shape_without_text_frame(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n| a | b |\n| - | - |\n| 1 | 2 |")

    with pytest.raises(ValueError, match="no text frame"):
        tools["AddAnimation"](
            path="deck.pptx", slide=1, shape_index=1, animation="fade", by_paragraph=True
        )


def test_add_pptx_animation_rejects_unknown_animation(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="Unknown animation"):
        tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="spin")


def test_add_pptx_animation_rejects_out_of_range_shape_index(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="2 shape"):
        tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=99, animation="fade")


def test_add_pptx_animation_out_of_range_slide_names_real_count(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="1 slides"):
        tools["AddAnimation"](path="deck.pptx", slide=5, shape_index=0, animation="fade")


def test_add_pptx_animation_is_medium_risk_and_requires_approval(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["AddAnimation"])
    assert metadata.risk_category == "WRITE_LOCAL"
    assert metadata.requires_approval is True


@pytest.mark.real_libreoffice
@pytest.mark.skipif(
    not _libreoffice_actually_works(),
    reason="LibreOffice not installed or not functional in this environment",
)
def test_add_pptx_animation_survives_libreoffice_conversion(tmp_path: Path) -> None:

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=1, animation="fly-in")

    convert_with_libreoffice(tmp_path / "deck.pptx", tmp_path)
    assert (tmp_path / "deck.pdf").is_file()


def test_add_pptx_animation_writes_the_registered_preset_for_every_animation(
    tmp_path: Path,
) -> None:
    """Every single one of the 203 vendored presets + 6 legacy aliases
    actually produces schema-valid, read-back-verified OOXML (via the
    real assert_ooxml_valid/_verify_animation_readback calls
    AddAnimation itself makes) -- not just the few spot-checked
    above. A real, cheap way to catch a bad id-renumbering/spid-retarget/
    duration-scaling edge case across the whole catalog at once, the same
    role test_set_pptx_transition_writes_the_registered_effect_for_
    every_transition plays for the 56-entry transition registry."""
    from coscribe_pptx.animation import (
        ANIMATION_ALIASES,
        ANIMATIONS,
        load_animation_presets,
    )
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    def effect_nodes() -> list[Any]:
        slide_el = Presentation(tmp_path / "deck.pptx").slides[0].element
        timing = slide_el.find(f"{{{_P_NS}}}timing")
        assert timing is not None
        return [cTn for cTn in timing.iter(f"{{{_P_NS}}}cTn") if cTn.get("presetClass")]

    for added, animation in enumerate(sorted(ANIMATIONS), start=1):
        tools["AddAnimation"](
            path="deck.pptx", slide=1, shape_index=0, animation=animation, trigger="with-previous"
        )

        # Aliases share their target's preset, so only the per-call count and the
        # newest node's preset prove each call wrote its own effect.
        effects = effect_nodes()
        assert len(effects) == added, animation
        preset = load_animation_presets()[ANIMATION_ALIASES.get(animation, animation)]
        assert effects[-1].get("presetID") == str(preset["preset_id"]), animation
        assert effects[-1].get("presetSubtype") == str(preset["preset_subtype"]), animation


def test_the_animation_preset_catalog_is_found_next_to_the_package() -> None:
    from coscribe_pptx.animation import _ANIMATION_PRESETS_PATH

    assert _ANIMATION_PRESETS_PATH.is_file()


def test_list_pptx_animation_types_matches_the_real_registry(tmp_path: Path) -> None:
    from coscribe_pptx.animation import ANIMATION_ALIASES, load_animation_presets

    tools = _tools_by_name(tmp_path)

    result = tools["ListSlideOptions"]("animations")

    assert result == sorted({*load_animation_presets(), *ANIMATION_ALIASES})
    assert len(result) == 203 + 6


def test_add_pptx_animation_new_catalog_preset_is_structurally_present(
    tmp_path: Path,
) -> None:
    """A preset from the full 203-entry catalog that was never one of the
    original 6 short-named presets -- proves the general parse/renumber/
    retarget path works for a name that never had hand-written XML, not
    just the 6 that used to."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="path_circle")

    prs = Presentation(tmp_path / "deck.pptx")
    title_id = prs.slides[0].shapes.title.shape_id
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    matches = [
        cTn
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.get("presetID") == "1" and cTn.get("presetClass") == "path"
    ]
    assert len(matches) == 1
    sp_tgt = matches[0].find(f".//{{{_P_NS}}}spTgt")
    assert sp_tgt.get("spid") == str(title_id)
    assert matches[0].find(f".//{{{_P_NS}}}animMotion") is not None


def test_add_pptx_animation_scales_duration_from_the_presets_own_default(
    tmp_path: Path,
) -> None:
    """entrance_fly's two <p:anim> nodes are each authored at dur=500 (its
    real default_duration_ms) -- requesting duration=2.0 (2000ms) must
    scale both by the same 4x ratio, not just plug 2000 into one of them."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    result = tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=0, animation="entrance_fly", duration=2.0
    )
    assert result["duration_ms"] == 2000

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    anim_durations = {
        cTn.get("dur")
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.getparent().tag == f"{{{_P_NS}}}cBhvr"
        and cTn.getparent().getparent().tag == f"{{{_P_NS}}}anim"
    }
    assert anim_durations == {"2000"}


def test_add_pptx_animation_non_scalable_preset_ignores_requested_duration(
    tmp_path: Path,
) -> None:
    """entrance_appear isn't duration-adjustable in real PowerPoint either
    (it's an instant toggle) -- a requested duration must be silently
    ignored rather than corrupting its authored 1ms timing, and the
    result must report the real duration actually used, not a value that
    implies the request took effect."""
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    result = tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=0, animation="entrance_appear", duration=5.0
    )

    assert result["duration_ms"] == 1


def test_add_pptx_animation_legacy_alias_and_full_name_produce_identical_xml(
    tmp_path: Path,
) -> None:
    """ "fade" (the pre-203-catalog short name) and "entrance_fade" (the
    real preset key it was always secretly implementing, per
    ANIMATION_ALIASES) must resolve to the exact same preset -- not two
    presets that happen to look similar."""
    import re

    from lxml import etree
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=1, animation="entrance_fade")

    prs = Presentation(tmp_path / "deck.pptx")
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    rows = [
        cTn
        for cTn in timing.iter(f"{{{_P_NS}}}cTn")
        if cTn.get("presetID") == "10" and cTn.get("presetClass") == "entr"
    ]
    assert len(rows) == 2
    # id (per-row running counter) and spid (the two calls deliberately
    # target different shapes) are both expected to differ -- strip both
    # before comparing everything else.
    normalized = [re.sub(r' (id|spid)="\d+"', "", etree.tostring(row).decode()) for row in rows]
    assert normalized[0] == normalized[1]


def test_list_pptx_animation_types_is_read_and_no_approval(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["ListSlideOptions"])
    assert metadata.risk_category == "READ"
    assert metadata.requires_approval is False


@pytest.mark.real_libreoffice
@pytest.mark.skipif(
    not _libreoffice_actually_works(),
    reason="LibreOffice not installed or not functional in this environment",
)
def test_add_pptx_animation_all_four_categories_survive_libreoffice_conversion(
    tmp_path: Path,
) -> None:
    """One preset from each of the 4 categories (entrance/emphasis/exit/
    path), mixed triggers, plus by_paragraph, on one real deck -- can't
    verify the animation *plays back* correctly in a static test (that
    needs a human watching real PowerPoint/LibreOffice), but a real
    subprocess conversion succeeding, plus a warnings-as-errors
    python-pptx round-trip, is the strongest automated check available."""
    import warnings

    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- alpha\n- beta\n- gamma")
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=0, animation="entrance_bounce", trigger="on-click"
    )
    tools["AddAnimation"](
        path="deck.pptx",
        slide=1,
        shape_index=1,
        animation="emphasis_teeter",
        trigger="with-previous",
    )
    tools["AddAnimation"](
        path="deck.pptx",
        slide=1,
        shape_index=1,
        animation="path_bean",
        trigger="after-previous",
        delay=0.2,
    )
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=0, animation="exit_bounce", trigger="after-previous"
    )
    tools["AddAnimation"](
        path="deck.pptx",
        slide=1,
        shape_index=1,
        animation="entrance_fly",
        by_paragraph=True,
        trigger="on-click",
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        prs = Presentation(tmp_path / "deck.pptx")
        assert len(prs.slides) == 1

    convert_with_libreoffice(tmp_path / "deck.pptx", tmp_path)
    assert (tmp_path / "deck.pdf").is_file()


# --- Animations next to what a slide already holds ---

_EVENTS = (
    f'<p:extLst xmlns:p="{_P_NS}" xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main">'
    '<p:ext uri="{E180D4A7-C9FB-4DFB-919C-405C955672EB}"><p14:showEvtLst>'
    '<p14:playEvt time="10" objId="99"/></p14:showEvtLst></p:ext></p:extLst>'
)


def _timing(path: Path) -> Any:
    from pptx import Presentation

    return Presentation(path).slides[0].element.find(f"{{{_P_NS}}}timing")


@pytest.mark.parametrize("tool", ["AddAnimation", "AddAudio", "AddVideo"])
def test_the_first_timing_goes_before_a_slides_extensions(tmp_path: Path, tool: str) -> None:
    from lxml import etree
    from pptx import Presentation

    from .helpers import _write_wav

    tools: Any = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    prs = Presentation(tmp_path / "deck.pptx")
    prs.slides[0].element.append(etree.fromstring(_EVENTS))
    prs.save(tmp_path / "deck.pptx")
    _write_wav(tmp_path / "a.wav")
    (tmp_path / "a.mp4").write_bytes(b"video")
    arguments: dict[str, Any] = {
        "AddAnimation": dict(shape_index=0, animation="fade", by_paragraph=True),
        "AddAudio": dict(audio_path="a.wav"),
        "AddVideo": dict(
            video_path="a.mp4", left_in=1, top_in=1, width_in=2, height_in=1, start="on-click"
        ),
    }

    receipt = tools[tool](path="deck.pptx", slide=1, **arguments[tool])["receipt"]

    slide = Presentation(tmp_path / "deck.pptx").slides[0].element
    children = [c.tag.rpartition("}")[2] for c in slide]
    assert children[-2:] == ["timing", "extLst"] and receipt["collateral"] == []


@pytest.mark.parametrize("trigger", ["with-previous", "after-previous"])
@pytest.mark.parametrize("audio_first", [True, False])
def test_an_automatic_animation_waits_for_the_main_sequence(
    tmp_path: Path, trigger: str, audio_first: bool
) -> None:
    from .helpers import _write_wav

    tools: Any = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    _write_wav(tmp_path / "a.wav")
    if audio_first:
        tools["AddAudio"](path="deck.pptx", slide=1, audio_path="a.wav")
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index=0, animation="fade", trigger=trigger
    )

    timing = _timing(tmp_path / "deck.pptx")
    [main] = timing.iterfind(f".//{{{_P_NS}}}cTn[@nodeType='mainSeq']")
    [begin] = timing.iterfind(f".//{{{_P_NS}}}cond[@evt='onBegin']/{{{_P_NS}}}tn")
    assert begin.get("val") == main.get("id")
    ids = [timer.get("id") for timer in timing.iter(f"{{{_P_NS}}}cTn")]
    assert len(ids) == len(set(ids))


# --- DeleteShape and what refers to the shape ---


def _flow(tmp_path: Path, *, grouped: bool = False) -> Path:
    """Intake -> Review -> Done, with two connectors. `grouped` puts Review into a group."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    boxes = []
    for number, name in enumerate(("Intake", "Review", "Done")):
        box = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, number * 2_000_000, 1_000_000, 1_000_000, 500_000
        )
        box.name = box.text = name
        boxes.append(box)
    for left, right in ((0, 1), (1, 2)):
        line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
        line.begin_connect(boxes[left], 3)
        line.end_connect(boxes[right], 1)
        line.name = f"Line {left}"
    if grouped:
        slide.shapes.add_group_shape([boxes[1]]).name = "Review group"
    prs.save(tmp_path / "deck.pptx")
    return tmp_path / "deck.pptx"


def _named(path: Path) -> dict[str, Any]:
    from pptx import Presentation

    return {shape.name: shape for shape in Presentation(path).slides[0].shapes}


def _places(path: Path) -> dict[str, tuple[int, ...]]:
    return {n: (s.left, s.top, s.width, s.height) for n, s in _named(path).items()}


def _dangling(path: Path) -> set[str]:
    from pptx import Presentation

    slide = Presentation(path).slides[0].element
    ids = set(slide.xpath(".//p:cNvPr/@id"))
    return set(slide.xpath(".//a:stCxn/@id | .//a:endCxn/@id | .//p:timing//@spid")) - ids


@pytest.mark.parametrize("grouped", [False, True])
def test_deleting_a_shape_frees_its_connectors_and_drops_its_animations(
    tmp_path: Path, grouped: bool
) -> None:
    path = _flow(tmp_path, grouped=grouped)
    tools: Any = _tools_by_name(tmp_path)
    target = "Review group" if grouped else "Review"
    for name in ("Intake", target, "Done"):
        tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=name, animation="fade")
    places = _places(path)

    result = tools["DeleteShape"](path="deck.pptx", slide=1, shape_index=target)

    shapes = _named(path)
    assert result["released_connectors"] == ["Line 0", "Line 1"]
    assert result["removed_animations"] == 1
    assert result["receipt"]["collateral"] == []
    assert _dangling(path) == set()
    del places[target]
    assert _places(path) == places
    # The ends at the shapes that stay are still glued.
    assert len(shapes["Line 0"]._element.xpath(".//a:stCxn")) == 1
    assert len(shapes["Line 1"]._element.xpath(".//a:endCxn")) == 1
    left = {t.get("spid") for t in _timing(path).iter(f"{{{_P_NS}}}spTgt")}
    assert left == {str(shapes["Intake"].shape_id), str(shapes["Done"].shape_id)}


@pytest.mark.parametrize("by_paragraph", [False, True])
def test_deleting_the_only_animated_shape_leaves_no_empty_timing(
    tmp_path: Path, by_paragraph: bool
) -> None:
    path = _flow(tmp_path)
    tools: Any = _tools_by_name(tmp_path)
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index="Done", animation="fade", by_paragraph=by_paragraph
    )
    tools["DeleteShape"](path="deck.pptx", slide=1, shape_index="Done")
    assert _timing(path) is None


@pytest.mark.parametrize("tool", ["AddAudio", "AddVideo"])
def test_deleting_media_drops_what_plays_it(tmp_path: Path, tool: str) -> None:
    from .helpers import _write_wav

    path = _flow(tmp_path)
    tools: Any = _tools_by_name(tmp_path)
    _write_wav(tmp_path / "a.wav")
    (tmp_path / "a.mp4").write_bytes(b"video")
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index="Done", animation="fade")
    box = dict(left_in=1, top_in=1, width_in=2, height_in=1, start="on-click")
    media = dict(audio_path="a.wav") if tool == "AddAudio" else dict(video_path="a.mp4", **box)
    name = tools[tool](path="deck.pptx", slide=1, **media)["shape_index"]

    receipt = tools["DeleteShape"](path="deck.pptx", slide=1, shape_index=str(name))["receipt"]

    assert receipt["collateral"] == [] and _dangling(path) == set()
    assert {t.get("spid") for t in _timing(path).iter(f"{{{_P_NS}}}spTgt")} == {
        str(_named(path)["Done"].shape_id)
    }


@pytest.mark.parametrize("tag", ["audio", "video"])
@pytest.mark.parametrize("animated", [True, False])
def test_media_outside_the_root_of_the_timing_survives_a_deletion(
    tmp_path: Path, tag: str, animated: bool
) -> None:
    from lxml import etree
    from pptx import Presentation

    path = _flow(tmp_path)
    tools: Any = _tools_by_name(tmp_path)
    (tmp_path / "a.mp4").write_bytes(b"video")
    box = dict(left_in=1, top_in=1, width_in=2, height_in=1, start="on-click")
    tools["AddVideo"](path="deck.pptx", slide=1, video_path="a.mp4", **box)
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index="Done", animation="fade")
    prs = Presentation(path)
    timing = prs.slides[0].element.find(f"{{{_P_NS}}}timing")
    media = next(timing.iter(f"{{{_P_NS}}}video"))
    media.attrib.clear()
    media.tag = f"{{{_P_NS}}}{tag}"
    nodes = timing.find(f"{{{_P_NS}}}tnLst")
    nodes.append(media)
    for sequence in list(timing.iter(f"{{{_P_NS}}}seq")):
        if sequence.find(f"{{{_P_NS}}}cTn").get("nodeType") == "interactiveSeq":
            sequence.getparent().remove(sequence)
    if not animated:
        nodes.remove(nodes[0])
        for builds in timing.findall(f"{{{_P_NS}}}bldLst"):
            timing.remove(builds)
    kept = etree.tostring(media, method="c14n", with_tail=False)
    prs.save(path)

    for shape in ("Review", "Done"):
        receipt = tools["DeleteShape"](path="deck.pptx", slide=1, shape_index=shape)["receipt"]
        assert receipt["collateral"] == [] and _dangling(path) == set()
        (left,) = _timing(path).iter(f"{{{_P_NS}}}{tag}")
        assert etree.tostring(left, method="c14n", with_tail=False) == kept
    name = Presentation(path).slides[0].shapes[-1].name
    tools["DeleteShape"](path="deck.pptx", slide=1, shape_index=name)
    assert _timing(path) is None


def test_a_shape_that_starts_another_ones_animation_is_not_deleted(tmp_path: Path) -> None:
    from lxml import etree
    from pptx import Presentation

    path = _flow(tmp_path)
    tools: Any = _tools_by_name(tmp_path)
    tools["AddAnimation"](path="deck.pptx", slide=1, shape_index="Done", animation="fade")
    prs = Presentation(path)
    review = next(s for s in prs.slides[0].shapes if s.name == "Review")
    main = prs.slides[0].element.find(f".//{{{_P_NS}}}cTn[@nodeType='mainSeq']")
    main.set("nodeType", "interactiveSeq")
    start = etree.Element(f"{{{_P_NS}}}stCondLst")
    click = etree.SubElement(start, f"{{{_P_NS}}}cond", evt="onClick", delay="0")
    target = etree.SubElement(click, f"{{{_P_NS}}}tgtEl")
    etree.SubElement(target, f"{{{_P_NS}}}spTgt", spid=str(review.shape_id))
    main.insert(0, start)
    prs.save(path)
    before = path.read_bytes()

    with pytest.raises(ValueError, match="starts the animation of another"):
        tools["DeleteShape"](path="deck.pptx", slide=1, shape_index="Review")
    assert path.read_bytes() == before
    # The shape it animates can go, and the sequence with it.
    tools["DeleteShape"](path="deck.pptx", slide=1, shape_index="Done")
    assert _timing(path) is None


def test_a_shape_named_by_a_recorded_event_is_not_deleted(tmp_path: Path) -> None:
    from lxml import etree
    from pptx import Presentation

    path = _flow(tmp_path)
    prs = Presentation(path)
    review = next(s for s in prs.slides[0].shapes if s.name == "Review")
    prs.slides[0].element.append(etree.fromstring(_EVENTS.replace("99", str(review.shape_id))))
    prs.save(path)
    tools: Any = _tools_by_name(tmp_path)
    with pytest.raises(ValueError, match="still refers to this shape"):
        tools["DeleteShape"](path="deck.pptx", slide=1, shape_index="Review")
