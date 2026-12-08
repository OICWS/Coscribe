from pathlib import Path

import pytest

from coscribe.tool_titles import current_tool_name
from coscribe.tools.office.pptx.toolkit import PresentationToolkit

from .helpers import _tools_by_name


def test_each_kind_lists_what_its_tool_accepts(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx import toolkit_helpers as th
    from coscribe.tools.office.pptx.animation import ANIMATIONS
    from coscribe.tools.office.pptx.transitions import TRANSITIONS

    options = _tools_by_name(tmp_path)["ListSlideOptions"]
    assert options("shapes") == sorted(th.SHAPE_TYPES)
    assert options("icons") == sorted(th.ICON_NAMES)
    assert options("transitions") == sorted(TRANSITIONS - {"none"})
    assert options("animations") == sorted(ANIMATIONS)


def test_an_unknown_kind_is_refused_with_the_kinds(tmp_path: Path) -> None:
    with pytest.raises(ValueError) as refused:
        PresentationToolkit(tmp_path).list_slide_options("colors")
    assert str(refused.value) == (
        "kind must be one of shapes, icons, transitions, animations, not 'colors'."
    )


def test_the_four_merged_tools_are_gone_and_their_ids_reach_it(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    for old in ("ListShapeTypes", "ListIcons", "ListTransitions", "ListAnimations"):
        assert old not in tools
        assert current_tool_name(old) == "ListSlideOptions"
    for old in ("list_pptx_shape_types", "list_pptx_icons"):
        assert current_tool_name(old) == "ListSlideOptions"


def test_a_call_by_an_old_list_id_lists_what_it_listed() -> None:
    from coscribe.tool_titles import current_tool_call

    assert current_tool_call("ListIcons", {}) == ("ListSlideOptions", {"kind": "icons"})
    assert current_tool_call("list_pptx_animation_types", {}) == (
        "ListSlideOptions",
        {"kind": "animations"},
    )
