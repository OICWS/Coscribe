from pathlib import Path
from typing import Any

import pytest

from tests.libreoffice_probe import convert_with_libreoffice

from .helpers import (
    _P14_NS,
    _P_NS,
    _libreoffice_actually_works,
    _tools_by_name,
)

_MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"


_P15_NS = "http://schemas.microsoft.com/office/powerpoint/2012/main"


_P159_NS = "http://schemas.microsoft.com/office/powerpoint/2015/09/main"


def test_set_pptx_transition_adds_transition_element(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["SetTransition"](path="deck.pptx", slide=1, transition="fade", duration=0.8)

    prs = Presentation(tmp_path / "deck.pptx")
    transition_el = prs.slides[0].element.find(f"{{{_P_NS}}}transition")
    assert transition_el is not None
    assert [c.tag.split("}")[-1] for c in transition_el] == ["fade"]
    # p14:dur is a PowerPoint-2010 extension attribute with no home in the
    # base ECMA-376 schema -- valid OOXML only because mc:Ignorable marks
    # its namespace prefix ignorable (see _mark_mce_ignorable's docstring).
    # A real slide always carries both together, not just the attribute.
    assert (prs.slides[0].element.get(f"{{{_MC_NS}}}Ignorable") or "").split() == ["p14"]


def test_set_pptx_transition_none_removes_any_existing_transition(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["SetTransition"](path="deck.pptx", slide=1, transition="fade")

    tools["SetTransition"](path="deck.pptx", slide=1, transition="none")

    prs = Presentation(tmp_path / "deck.pptx")
    assert prs.slides[0].element.find(f"{{{_P_NS}}}transition") is None
    # No p14: content left on the slide -- mc:Ignorable shouldn't still
    # claim there is any.
    assert prs.slides[0].element.get(f"{{{_MC_NS}}}Ignorable") is None


def test_set_pptx_transition_replaces_rather_than_duplicates(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["SetTransition"](path="deck.pptx", slide=1, transition="fade")

    tools["SetTransition"](path="deck.pptx", slide=1, transition="wipe")

    prs = Presentation(tmp_path / "deck.pptx")
    transitions = prs.slides[0].element.findall(f"{{{_P_NS}}}transition")
    assert len(transitions) == 1
    assert [c.tag.split("}")[-1] for c in transitions[0]] == ["wipe"]


def test_set_pptx_transition_rejects_unknown_transition(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="Unknown transition"):
        tools["SetTransition"](path="deck.pptx", slide=1, transition="not-a-real-transition")


def test_set_pptx_transition_supports_a_p14_extension_effect(tmp_path: Path) -> None:
    """ "vortex" lives in the PowerPoint-2010 extension namespace (p14),
    not the base ECMA-376 "p" namespace fade/push/wipe use -- both the
    effect element itself and the p14:dur attribute need mc:Ignorable."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["SetTransition"](path="deck.pptx", slide=1, transition="vortex", duration=0.8)

    prs = Presentation(tmp_path / "deck.pptx")
    transition_el = prs.slides[0].element.find(f"{{{_P_NS}}}transition")
    assert transition_el is not None
    effect = transition_el[0]
    assert effect.tag == f"{{{_P14_NS}}}vortex"
    assert effect.get("dir") == "r"
    assert (prs.slides[0].element.get(f"{{{_MC_NS}}}Ignorable") or "").split() == ["p14"]


def test_set_pptx_transition_supports_a_p159_extension_effect(tmp_path: Path) -> None:
    """ "morph" is the one native transition in the newest (2015/09,
    p159) extension namespace."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["SetTransition"](path="deck.pptx", slide=1, transition="morph")

    prs = Presentation(tmp_path / "deck.pptx")
    transition_el = prs.slides[0].element.find(f"{{{_P_NS}}}transition")
    effect = transition_el[0]
    assert effect.tag == f"{{{_P159_NS}}}morph"
    ignorable = (prs.slides[0].element.get(f"{{{_MC_NS}}}Ignorable") or "").split()
    assert set(ignorable) == {"p14", "p159"}


def test_every_ignorable_prefix_is_declared_on_the_slide_root(tmp_path: Path) -> None:
    """PowerPoint asks to repair a slide whose mc:Ignorable names a prefix only a descendant
    declares (found on Windows with a Morph transition); the saved root must declare each one."""
    import zipfile

    from lxml import etree

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["SetTransition"](path="deck.pptx", slide=1, transition="morph")

    with zipfile.ZipFile(tmp_path / "deck.pptx") as package:
        root = etree.fromstring(package.read("ppt/slides/slide1.xml"))
    ignorable = (root.get(f"{{{_MC_NS}}}Ignorable") or "").split()
    assert ignorable and all(prefix in root.nsmap for prefix in ignorable)
    assert root.nsmap["p159"] == _P159_NS


def test_set_pptx_transition_switching_namespaces_cleans_up_the_old_prefix(
    tmp_path: Path,
) -> None:
    """p14 -> p15 -> base "p": each switch must leave mc:Ignorable naming
    only the prefix(es) the *current* transition actually uses, not a
    stale leftover from whichever effect was set before it."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["SetTransition"](path="deck.pptx", slide=1, transition="vortex")  # p14
    tools["SetTransition"](path="deck.pptx", slide=1, transition="fracture")  # p15
    prs = Presentation(tmp_path / "deck.pptx")
    ignorable = (prs.slides[0].element.get(f"{{{_MC_NS}}}Ignorable") or "").split()
    assert set(ignorable) == {"p14", "p15"}

    tools["SetTransition"](path="deck.pptx", slide=1, transition="fade")  # base "p"
    prs = Presentation(tmp_path / "deck.pptx")
    ignorable = (prs.slides[0].element.get(f"{{{_MC_NS}}}Ignorable") or "").split()
    assert ignorable == ["p14"]  # only the p14:dur attribute remains foreign


def test_set_pptx_transition_resolves_legacy_aliases(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    tools["SetTransition"](path="deck.pptx", slide=1, transition="wheel")  # alias for "clock"

    prs = Presentation(tmp_path / "deck.pptx")
    transition_el = prs.slides[0].element.find(f"{{{_P_NS}}}transition")
    effect = transition_el[0]
    assert effect.tag == f"{{{_P_NS}}}wheel"
    assert effect.get("spokes") == "1"


def test_set_pptx_transition_writes_the_registered_effect_for_every_transition(
    tmp_path: Path,
) -> None:
    """Every single one of the 48 native transitions + 8 aliases actually
    produces schema-valid OOXML (via the real assert_ooxml_valid call
    SetTransition itself makes) -- not just the few spot-checked
    above. A real, cheap way to catch a typo'd element/attribute name
    across the whole retyped registry at once."""
    from coscribe_pptx.transitions import TRANSITION_ALIASES, TRANSITION_SPECS

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    from lxml import etree
    from pptx import Presentation

    for transition in (*TRANSITION_SPECS, *TRANSITION_ALIASES):
        tools["SetTransition"](path="deck.pptx", slide=1, transition=transition)

        spec = TRANSITION_SPECS[TRANSITION_ALIASES.get(transition, transition)]
        slide_el = Presentation(tmp_path / "deck.pptx").slides[0].element
        transitions = slide_el.findall(f"{{{_P_NS}}}transition")
        assert len(transitions) == 1, transition
        effects = [etree.QName(child).localname for child in transitions[0]]
        assert effects == [spec["element"].split(":")[-1]], transition


def test_list_pptx_transition_types_matches_the_real_registry(tmp_path: Path) -> None:
    from coscribe_pptx.transitions import TRANSITION_ALIASES, TRANSITION_SPECS

    tools = _tools_by_name(tmp_path)

    result = tools["ListSlideOptions"]("transitions")

    assert result == sorted({*TRANSITION_SPECS, *TRANSITION_ALIASES})
    assert "none" not in result
    assert len(result) == 48 + 8


def test_set_pptx_transition_out_of_range_slide_names_real_count(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="1 slides"):
        tools["SetTransition"](path="deck.pptx", slide=5, transition="fade")


def test_set_pptx_transition_is_medium_risk_and_requires_approval(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["SetTransition"])
    assert metadata.risk_category == "WRITE_LOCAL"
    assert metadata.requires_approval is True


@pytest.mark.real_libreoffice
@pytest.mark.skipif(
    not _libreoffice_actually_works(),
    reason="LibreOffice not installed or not functional in this environment",
)
def test_set_pptx_transition_survives_libreoffice_conversion(tmp_path: Path) -> None:

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["SetTransition"](path="deck.pptx", slide=1, transition="fade", duration=0.8)

    convert_with_libreoffice(tmp_path / "deck.pptx", tmp_path)
    assert (tmp_path / "deck.pdf").is_file()


@pytest.mark.real_libreoffice
@pytest.mark.skipif(
    not _libreoffice_actually_works(),
    reason="LibreOffice not installed or not functional in this environment",
)
def test_set_pptx_transition_exotic_effects_survive_libreoffice_conversion(
    tmp_path: Path,
) -> None:
    """A mix across all 4 namespace tiers (base "p", p14, p15, p159) plus
    a legacy alias, on one real 5-slide deck -- not just the single base
    "fade" case above. Can't verify the transition *animation* itself in
    a static test (that needs a human watching real PowerPoint/LibreOffice
    play it back), but a real subprocess conversion succeeding, plus a
    warnings-as-errors python-pptx round-trip, is the strongest automated
    check available: it proves the file isn't corrupted the way a
    hand-XML mistake across a 48-entry retyped registry plausibly could
    produce for at least one entry."""
    import warnings

    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx",
        content="# S1\n- a\n---\n# S2\n- b\n---\n# S3\n- c\n---\n# S4\n- d\n---\n# S5\n- e",
    )
    for slide, transition in enumerate(["vortex", "fracture", "morph", "fade", "wheel"], start=1):
        tools["SetTransition"](path="deck.pptx", slide=slide, transition=transition, duration=0.7)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        prs = Presentation(tmp_path / "deck.pptx")
        assert len(prs.slides) == 5

    convert_with_libreoffice(tmp_path / "deck.pptx", tmp_path)
    assert (tmp_path / "deck.pdf").is_file()


# --- What a new transition keeps ---

_NS = f'xmlns:p="{_P_NS}" xmlns:p14="{_P14_NS}" xmlns:mc="{_MC_NS}"'
_SETTINGS = 'advClick="0" advTm="6000"'
_PLAIN = (
    f'<p:transition {_NS} spd="med" p14:dur="700" {_SETTINGS}>'
    '<p:push dir="u"/>{sound}</p:transition>'
)
_WRAPPED = (
    f'<mc:AlternateContent {_NS}><mc:Choice Requires="p14">'
    f'<p:transition spd="med" p14:dur="700" {_SETTINGS}><p:push dir="u"/>{{sound}}</p:transition>'
    f'</mc:Choice><mc:Fallback><p:transition spd="med" {_SETTINGS}><p:push dir="u"/>{{sound}}'
    "</p:transition></mc:Fallback></mc:AlternateContent>"
)
_SOUND = "<p:sndAc><p:endSnd/></p:sndAc>"
_EVENTS = (
    f'<p:extLst {_NS}><p:ext uri="{{E180D4A7-C9FB-4DFB-919C-405C955672EB}}"><p14:showEvtLst>'
    '<p14:playEvt time="10" objId="99"/></p14:showEvtLst></p:ext></p:extLst>'
)


def _deck_with(tmp_path: Path, *children: str, animated: bool = False) -> Path:
    """A slide with these children after its content, as PowerPoint would have written them."""
    from lxml import etree
    from pptx import Presentation

    tools: Any = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    if animated:
        tools["AddAnimation"](path="deck.pptx", slide=1, shape_index=0, animation="fade")
    prs = Presentation(tmp_path / "deck.pptx")
    slide = prs.slides[0].element
    timing = slide.find(f"{{{_P_NS}}}timing")
    for child in map(etree.fromstring, children):
        if timing is not None and not child.tag.endswith("extLst"):
            timing.addprevious(child)
        else:
            slide.append(child)
    if "p14:dur" in "".join(children):
        slide.set(f"{{{_MC_NS}}}Ignorable", "p14")
        etree.cleanup_namespaces(slide, top_nsmap={"p14": _P14_NS}, keep_ns_prefixes=["p14"])
    prs.save(tmp_path / "deck.pptx")
    return tmp_path / "deck.pptx"


def _slide_element(path: Path) -> Any:
    from pptx import Presentation

    return Presentation(path).slides[0].element


def _set(path: Path, transition: str, **more: Any) -> dict[str, Any]:
    tools: Any = _tools_by_name(path.parent)
    return tools["SetTransition"](path=path.name, slide=1, transition=transition, **more)


@pytest.mark.parametrize("animated", [False, True])
@pytest.mark.parametrize("before", [(), (_PLAIN,), (_WRAPPED,)])
@pytest.mark.parametrize("events", [(), (_EVENTS,)])
@pytest.mark.parametrize("effect", ["fade", "morph", "none"])
def test_a_transition_goes_where_the_schema_wants_it(
    tmp_path: Path, animated: bool, before: tuple[str, ...], events: tuple[str, ...], effect: str
) -> None:
    from lxml import etree

    children = [child.format(sound="") for child in before] + list(events)
    path = _deck_with(tmp_path, *children, animated=animated)
    old = _slide_element(path)

    receipt = _set(path, effect)["receipt"]

    slide = _slide_element(path)
    assert receipt["collateral"] == []
    found = list(slide.iter(f"{{{_P_NS}}}transition"))
    assert len(found) == (1 if effect != "none" or before else 0)
    assert slide.find(f"{{{_MC_NS}}}AlternateContent") is None
    for tag in ("timing", "extLst"):
        kept = [s.find(f"{{{_P_NS}}}{tag}") for s in (old, slide)]
        texts = [
            None if k is None else etree.tostring(k, method="c14n", exclusive=True) for k in kept
        ]
        assert texts[0] == texts[1]


@pytest.mark.parametrize("before", [_PLAIN, _WRAPPED])
@pytest.mark.parametrize("sound", ["", _SOUND])
@pytest.mark.parametrize(
    "effect,duration,element",
    [("wipe", 0.5, "wipe"), ("push", 0.5, "push"), ("vortex", 2, "vortex"), ("none", 1, None)],
)
def test_a_transition_keeps_when_the_slide_advances_and_its_sound(
    tmp_path: Path, before: str, sound: str, effect: str, duration: float, element: str | None
) -> None:
    path = _deck_with(tmp_path, before.format(sound=sound))

    receipt = _set(path, effect, duration=duration)["receipt"]

    [transition] = _slide_element(path).iter(f"{{{_P_NS}}}transition")
    assert (transition.get("advClick"), transition.get("advTm")) == ("0", "6000")
    names = [child.tag.rpartition("}")[2] for child in transition]
    assert names == [n for n in (element, "sndAc" if sound else None) if n]
    if effect == "push":
        # Only the duration was asked for.
        assert transition[0].get("dir") == "u"
    assert receipt == {
        "requested": ["transition slide 1"],
        "allowed_consequences": receipt["allowed_consequences"],
        "collateral": [],
    }


@pytest.mark.parametrize("before", [_PLAIN, _WRAPPED])
def test_the_transition_it_already_has_changes_nothing(tmp_path: Path, before: str) -> None:
    from lxml import etree

    path = _deck_with(tmp_path, before.format(sound=_SOUND))
    old = etree.tostring(_slide_element(path))
    assert _set(path, "push", duration=0.7)["receipt"]["requested"] == []
    assert etree.tostring(_slide_element(path)) == old


@pytest.mark.parametrize("spd", ['spd="med"', ""])
@pytest.mark.parametrize("duration", [0.6, 0.75, 1.4])
def test_a_duration_is_written_where_the_file_names_only_a_speed(
    tmp_path: Path, spd: str, duration: float
) -> None:
    path = _deck_with(tmp_path, _PLAIN.format(sound="").replace('spd="med" p14:dur="700"', spd))
    receipt = _set(path, "push", duration=duration)["receipt"]
    assert receipt["requested"] == ["transition slide 1"]
    [transition] = _slide_element(path).iter(f"{{{_P_NS}}}transition")
    assert transition.get(f"{{{_P14_NS}}}dur") == str(round(duration * 1000))
    assert transition[0].get("dir") == "u"


def test_a_transition_that_loses_the_advance_time_is_refused(tmp_path: Path) -> None:
    """The save check sees it apart from the effect, whoever writes the file."""
    from coscribe_pptx.verification import EditScope
    from pptx import Presentation

    path = _deck_with(tmp_path, _PLAIN.format(sound=""))
    before = path.read_bytes()
    prs = Presentation(path)
    scope = EditScope(prs)
    scope.slide_field(1, "transition")
    del prs.slides[0].element.find(f"{{{_P_NS}}}transition").attrib["advTm"]
    prs.save(path)
    assert scope.compare(before, path.read_bytes()).collateral == ["slide advance slide 1"]
