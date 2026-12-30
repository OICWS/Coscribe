from pathlib import Path
from typing import Any

import pytest

from tests.pptx_fixtures import write_smartart_fixture as _write_smartart_fixture

from .helpers import (
    _tools_by_name,
)

# --- ListShapes / EditShape (Tier 1: editing an existing deck) ---


def test_list_pptx_shapes_describes_icon_list_shapes(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    content = "layout: icon-list FF0000\n# Icons\n- [A] alpha\n- [B] beta\n"
    tools["WritePresentation"](path="deck.pptx", content=content)

    result = tools["ListShapes"](path="deck.pptx", slide=1)
    assert result["slide"] == 1
    shapes = result["shapes"]
    assert result["shape_count"] == len(shapes) == 5

    title = shapes[0]
    assert title["is_placeholder"] is True
    assert title["text_preview"] == "Icons"

    icon_a = shapes[1]
    assert icon_a["text_preview"] == "A"
    assert icon_a["fill"] == "#FF0000"
    assert icon_a["is_table"] is False
    assert isinstance(icon_a["left_in"], float)
    assert isinstance(icon_a["rotation"], float)


def test_list_pptx_shapes_reports_table_dimensions(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    content = "# Table\n| A | B | C |\n| --- | --- | --- |\n| 1 | 2 | 3 |\n"
    tools["WritePresentation"](path="deck.pptx", content=content)

    result = tools["ListShapes"](path="deck.pptx", slide=1)
    table_shape = next(s for s in result["shapes"] if s["is_table"])
    assert table_shape["table_dimensions"] == {"rows": 2, "cols": 3}
    assert table_shape["fill"] is None  # GraphicFrame has no .fill at all


def test_list_pptx_shapes_theme_color_fill_reports_theme_reference(tmp_path: Path) -> None:
    """An icon-list slide with no explicit accent (follows the deck's
    theme accent1, see WritePresentation's `theme` parameter) must report its
    fill as a "theme:" reference, not try (and fail) to resolve it to a
    literal RGB -- a SchemeColor has no .rgb property at all."""
    tools = _tools_by_name(tmp_path)
    content = "layout: icon-list\n# Icons\n- [A] alpha\n"
    tools["WritePresentation"](path="deck.pptx", content=content)

    result = tools["ListShapes"](path="deck.pptx", slide=1)
    icon = next(s for s in result["shapes"] if s["text_preview"] == "A")
    assert icon["fill"] == "theme:ACCENT_1"


def test_list_pptx_shapes_rejects_out_of_range_slide(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    with pytest.raises(ValueError, match="out of range"):
        tools["ListShapes"](path="deck.pptx", slide=2)


# --- SmartArt detection/extraction + DeleteShape ---
#
# python-pptx has no SmartArt-creation API at all (and neither does any
# other library -- the layout algorithm lives in PowerPoint itself, not
# the file format), so there's no way to build a real SmartArt-bearing
# .pptx through python-pptx's own object model the way every other
# fixture in this file is built. `write_smartart_fixture` (in
# `pptx_fixtures.py`, shared with the golden tests) instead
# hand-writes the real OOXML structure directly into a python-pptx-saved
# file's zip package -- the exact <a:graphicData uri=".../diagram">/
# <dgm:relIds r:dm=.../<dgm:pt>/<dgm:t> shape cross-checked against two
# independent, real, working OOXML-consuming implementations (Apache
# POI's XSLFDiagram, LibreOffice's oox diagram filter -- see this
# module's own _SMARTART_NS comment), not guessed.


def test_list_pptx_shapes_detects_smartart_and_extracts_node_text(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    _write_smartart_fixture(tmp_path / "smartart.pptx")

    shapes = tools["ListShapes"](path="smartart.pptx", slide=1)["shapes"]
    assert len(shapes) == 1
    assert shapes[0]["is_smartart"] is True
    assert shapes[0]["smartart_text"] == ["Plan", "Build phase", "Ship"]


def test_list_pptx_shapes_non_smartart_shape_reports_false_and_none(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    shapes = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    for shape in shapes:
        assert shape["is_smartart"] is False
        assert shape["smartart_text"] is None


def test_delete_pptx_shape_removes_smartart_and_survives_round_trip(tmp_path: Path) -> None:
    import warnings

    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    _write_smartart_fixture(tmp_path / "smartart.pptx")

    result = tools["DeleteShape"](path="smartart.pptx", slide=1, shape_index=0)
    assert result == {
        "path": "smartart.pptx",
        "slide": 1,
        "shape_index": 0,
        "receipt": {
            "requested": ["slide 1 shape 99"],
            "allowed_consequences": [],
            "collateral": [],
        },
    }

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        prs = Presentation(str(tmp_path / "smartart.pptx"))
    assert list(prs.slides[0].shapes) == []


# --- ReadSlideXml / EditSlideXml -- the generic OOXML escape hatch ---


def test_read_pptx_xml_smartart_auto_returns_the_linked_data_part(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    _write_smartart_fixture(tmp_path / "smartart.pptx")

    result = tools["ReadSlideXml"](path="smartart.pptx", slide=1, shape_index=0)

    assert result["source"] == "smartart_data"
    assert "Plan" in result["xml"]
    assert "Build" in result["xml"]
    assert "Ship" in result["xml"]


def test_read_pptx_xml_smartart_part_shape_returns_the_graphicframe_wrapper(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    _write_smartart_fixture(tmp_path / "smartart.pptx")

    result = tools["ReadSlideXml"](path="smartart.pptx", slide=1, shape_index=0, part="shape")

    assert result["source"] == "shape"
    assert "graphicFrame" in result["xml"]
    # The real node text lives in the linked data part, not here.
    assert "Plan" not in result["xml"]


def test_read_pptx_xml_non_smartart_shape_returns_its_own_inline_xml(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")

    result = tools["ReadSlideXml"](path="deck.pptx", slide=1, shape_index=0)

    assert result["source"] == "shape"
    assert "Real Title" in result["xml"]


def test_read_pptx_xml_smartart_data_part_on_a_non_smartart_shape_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    with pytest.raises(ValueError, match="isn't SmartArt"):
        tools["ReadSlideXml"](path="deck.pptx", slide=1, shape_index=0, part="smartart_data")


def test_read_pptx_xml_rejects_an_invalid_part_argument(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    with pytest.raises(ValueError, match='"auto", "shape", or "smartart_data"'):
        tools["ReadSlideXml"](path="deck.pptx", slide=1, shape_index=0, part="bogus")


def test_edit_pptx_xml_smartart_node_text_persists_and_round_trips(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    _write_smartart_fixture(tmp_path / "smartart.pptx")

    result = tools["EditSlideXml"](
        path="smartart.pptx",
        slide=1,
        shape_index=0,
        xpath=".//dgm:t[.//a:t='Plan']//a:t",
        new_text="PLANNED START",
    )
    assert result == {
        "path": "smartart.pptx",
        "slide": 1,
        "shape_index": 0,
        "source": "smartart_data",
        "receipt": {
            "requested": ["ppt/diagrams/data1.xml"],
            "allowed_consequences": [],
            "collateral": [],
        },
    }

    # Read back through the same path a real conversation would use --
    # ListShapes' own smartart_text, not a re-parse of internals.
    shapes = tools["ListShapes"](path="smartart.pptx", slide=1)["shapes"]
    assert shapes[0]["smartart_text"] == ["PLANNED START", "Build phase", "Ship"]


def test_edit_pptx_xml_only_touches_the_targeted_shape_not_a_sibling(tmp_path: Path) -> None:
    """Regression test for a real bug caught before it shipped: `//foo` in
    XPath means "search the whole document this node belongs to", not
    "search this node's own descendants" -- calling `.xpath("//a:t")`
    directly on a live shape element (which lives inside the full
    <p:sld> tree alongside every other shape) would match a *sibling*
    shape's text too. Here, shape_index=0's own text is "Real Title" and
    shape_index=1's is "a bullet" -- each unique across the whole slide.
    Asking to edit shape_index=0 with an xpath that only matches text
    actually inside shape_index=1 must find *nothing* (proving the
    search was correctly scoped to shape 0 alone), not silently succeed
    against the wrong shape."""
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")

    with pytest.raises(ValueError, match="matched 0 element"):
        tools["EditSlideXml"](
            path="deck.pptx",
            slide=1,
            shape_index=0,
            xpath=".//a:t[.='a bullet']",
            new_text="hijacked",
        )

    # The sibling shape's real text must be completely untouched.
    shapes = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    assert shapes[1]["text_preview"] == "a bullet"


def test_edit_pptx_xml_shape_text_persists_and_stays_schema_valid(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")

    result = tools["EditSlideXml"](
        path="deck.pptx", slide=1, shape_index=0, xpath=".//a:t", new_text="Edited Title"
    )
    assert result == {
        "path": "deck.pptx",
        "slide": 1,
        "shape_index": 0,
        "source": "shape",
        "receipt": {
            "requested": ["slide 1 shape 2"],
            "allowed_consequences": [],
            "collateral": [],
        },
    }

    shapes = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    assert shapes[0]["text_preview"] == "Edited Title"


def test_edit_pptx_xml_preserves_shape_order(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")
    before = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]

    tools["EditSlideXml"](
        path="deck.pptx", slide=1, shape_index=1, xpath=".//a:t", new_text="Edited bullet"
    )

    after = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    assert len(after) == len(before)
    assert after[0]["text_preview"] == before[0]["text_preview"]
    assert after[1]["text_preview"] == "Edited bullet"


def test_edit_pptx_xml_set_attributes_persists_a_real_attribute_change(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")

    tools["EditSlideXml"](
        path="deck.pptx",
        slide=1,
        shape_index=1,
        xpath=".//p:cNvPr",
        set_attributes="name=My Custom Shape Name",
    )

    result = tools["ReadSlideXml"](path="deck.pptx", slide=1, shape_index=1)
    assert 'name="My Custom Shape Name"' in result["xml"]


def test_edit_pptx_xml_set_attributes_parses_multiple_lines(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    _write_smartart_fixture(tmp_path / "smartart.pptx")

    tools["EditSlideXml"](
        path="smartart.pptx",
        slide=1,
        shape_index=0,
        xpath=".//dgm:pt[@modelId='11']",
        set_attributes="type=sibTrans\ncxnId=y",
    )

    result = tools["ReadSlideXml"](path="smartart.pptx", slide=1, shape_index=0)
    assert 'type="sibTrans"' in result["xml"]
    assert 'cxnId="y"' in result["xml"]


def test_edit_pptx_xml_set_attributes_rejects_a_line_with_no_equals_sign(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")

    with pytest.raises(ValueError, match="has no '='"):
        tools["EditSlideXml"](
            path="deck.pptx",
            slide=1,
            shape_index=1,
            xpath=".//p:cNvPr",
            set_attributes="not-a-valid-line",
        )


def test_edit_pptx_xml_rejects_invalid_ooxml_without_touching_the_file(tmp_path: Path) -> None:
    """A real schema-rejected edit -- `bookmarkId` isn't an allowed
    attribute on `<p:sp>` (confirmed by the real ECMA-376 Transitional
    schema this file already vendors) -- proves assert_ooxml_valid is
    genuinely wired into EditSlideXml's write path, same guarantee every
    other hand-XML tool in this module makes: an invalid result means the
    file was never modified."""
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")
    before = tools["ReadSlideXml"](path="deck.pptx", slide=1, shape_index=0)["xml"]

    with pytest.raises(RuntimeError, match="failed schema validation"):
        tools["EditSlideXml"](
            path="deck.pptx",
            slide=1,
            shape_index=0,
            xpath=".",
            set_attributes="a:bookmarkId=coscribe-test",
        )

    after = tools["ReadSlideXml"](path="deck.pptx", slide=1, shape_index=0)["xml"]
    assert after == before


def test_edit_pptx_xml_requires_new_text_or_set_attributes(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")

    with pytest.raises(ValueError, match="nothing to change"):
        tools["EditSlideXml"](path="deck.pptx", slide=1, shape_index=0, xpath=".//a:t")


def test_edit_pptx_xml_rejects_an_ambiguous_match(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    _write_smartart_fixture(tmp_path / "smartart.pptx")

    with pytest.raises(ValueError, match="matched 10 element"):
        tools["EditSlideXml"](
            path="smartart.pptx", slide=1, shape_index=0, xpath=".//dgm:pt", new_text="x"
        )


def test_edit_pptx_xml_rejects_a_non_element_match(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Real Title\n- a bullet\n")

    with pytest.raises(ValueError, match="not an element"):
        tools["EditSlideXml"](
            path="deck.pptx", slide=1, shape_index=0, xpath=".//a:t/text()", new_text="x"
        )


def test_edit_pptx_xml_smartart_data_requires_a_smartart_shape(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    with pytest.raises(ValueError, match="isn't SmartArt"):
        tools["EditSlideXml"](
            path="deck.pptx",
            slide=1,
            shape_index=0,
            xpath=".",
            new_text="x",
            part="smartart_data",
        )


def test_delete_pptx_shape_removes_only_that_shape(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    before = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]

    tools["DeleteShape"](path="deck.pptx", slide=1, shape_index=1)

    after = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    assert len(after) == len(before) - 1
    assert after[0]["index"] == 0
    assert after[0]["text_preview"] == before[0]["text_preview"]


def test_delete_pptx_shape_rejects_out_of_range_shape_index(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    with pytest.raises(ValueError, match="2 shape"):
        tools["DeleteShape"](path="deck.pptx", slide=1, shape_index=99)


def test_delete_pptx_shape_is_medium_risk_and_requires_approval(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["DeleteShape"])
    assert metadata.risk_category == "WRITE_LOCAL"
    assert metadata.requires_approval is True


def test_edit_pptx_shape_changes_geometry_rotation_and_fill(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Emu, Inches

    tools = _tools_by_name(tmp_path)
    content = "layout: icon-list FF0000\n# Icons\n- [A] alpha\n"
    tools["WritePresentation"](path="deck.pptx", content=content)

    result = tools["EditShape"](
        path="deck.pptx",
        slide=1,
        shape_index=1,
        left_in=2.0,
        top_in=3.0,
        width_in=1.5,
        height_in=1.5,
        rotation=45.0,
        fill_color="00FF00",
    )
    assert result["written"] == {
        "left_in": 2.0,
        "top_in": 3.0,
        "width_in": 1.5,
        "height_in": 1.5,
        "rotation": 45.0,
        "fill_color": "00FF00",
    }
    assert result["shape"]["left_in"] == 2.0
    assert result["shape"]["rotation"] == 45.0
    assert result["shape"]["fill"] == "#00FF00"

    prs = Presentation(str(tmp_path / "deck.pptx"))
    icon = list(prs.slides[0].shapes)[1]
    assert icon.left == Inches(2.0)
    assert icon.top == Inches(3.0)
    assert icon.width == Emu(Inches(1.5))
    assert icon.height == Emu(Inches(1.5))
    assert icon.rotation == 45.0
    assert icon.fill.fore_color.rgb == RGBColor.from_string("00FF00")


def test_edit_pptx_shape_partial_update_leaves_other_properties_alone(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    content = "layout: icon-list FF0000\n# Icons\n- [A] alpha\n"
    tools["WritePresentation"](path="deck.pptx", content=content)

    before = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"][1]
    tools["EditShape"](path="deck.pptx", slide=1, shape_index=1, rotation=90.0)

    prs = Presentation(str(tmp_path / "deck.pptx"))
    icon = list(prs.slides[0].shapes)[1]
    assert icon.rotation == 90.0
    assert round(icon.left / 914400, 2) == before["left_in"]
    assert round(icon.top / 914400, 2) == before["top_in"]
    assert str(icon.fill.fore_color.rgb) == "FF0000"  # untouched


def test_edit_pptx_shape_rejects_no_properties_given(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx", content="layout: icon-list\n# Icons\n- [A] alpha\n"
    )
    with pytest.raises(ValueError, match="at least one property"):
        tools["EditShape"](path="deck.pptx", slide=1, shape_index=1)


def test_edit_pptx_shape_rejects_bad_fill_color(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx", content="layout: icon-list\n# Icons\n- [A] alpha\n"
    )
    with pytest.raises(ValueError, match="6-hex-digit color"):
        tools["EditShape"](path="deck.pptx", slide=1, shape_index=1, fill_color="#00FF00")


def test_edit_pptx_shape_rejects_out_of_range_shape_index(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    with pytest.raises(ValueError, match="shape_index"):
        tools["EditShape"](path="deck.pptx", slide=1, shape_index=99, rotation=10.0)


def test_edit_pptx_shape_rejects_fill_color_on_a_table(tmp_path: Path) -> None:
    """A table (GraphicFrame) has no .fill attribute at all -- must raise
    a clear error, not an unhandled AttributeError."""
    tools = _tools_by_name(tmp_path)
    content = "# Table\n| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    tools["WritePresentation"](path="deck.pptx", content=content)

    shapes = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    table_index = next(s["index"] for s in shapes if s["is_table"])
    with pytest.raises(ValueError, match="no fill to set"):
        tools["EditShape"](path="deck.pptx", slide=1, shape_index=table_index, fill_color="00FF00")


def test_edit_pptx_shape_sets_two_color_gradient_fill(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.enum.dml import MSO_FILL

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx", content="layout: icon-list\n# Icons\n- [A] alpha\n"
    )

    tools["EditShape"](
        path="deck.pptx", slide=1, shape_index=1, fill_color="0F172A", fill_color_2="38BDF8"
    )

    prs = Presentation(tmp_path / "deck.pptx")
    shape = list(prs.slides[0].shapes)[1]
    assert shape.fill.type == MSO_FILL.GRADIENT
    stops = shape.fill.gradient_stops
    assert str(stops[0].color.rgb) == "0F172A"
    assert str(stops[1].color.rgb) == "38BDF8"


def test_edit_pptx_shape_gradient_angle_applies(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx", content="layout: icon-list\n# Icons\n- [A] alpha\n"
    )

    tools["EditShape"](
        path="deck.pptx",
        slide=1,
        shape_index=1,
        fill_color="0F172A",
        fill_color_2="38BDF8",
        gradient_angle=45.0,
    )

    prs = Presentation(tmp_path / "deck.pptx")
    shape = list(prs.slides[0].shapes)[1]
    assert shape.fill.gradient_angle == 45.0


def test_edit_pptx_shape_fill_color_2_without_fill_color_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx", content="layout: icon-list\n# Icons\n- [A] alpha\n"
    )
    with pytest.raises(ValueError, match="fill_color_2 needs fill_color"):
        tools["EditShape"](path="deck.pptx", slide=1, shape_index=1, fill_color_2="38BDF8")


def test_edit_pptx_shape_gradient_angle_without_fill_color_2_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx", content="layout: icon-list\n# Icons\n- [A] alpha\n"
    )
    with pytest.raises(ValueError, match="gradient_angle only applies"):
        tools["EditShape"](
            path="deck.pptx", slide=1, shape_index=1, fill_color="0F172A", gradient_angle=45.0
        )


def test_edit_pptx_shape_sets_text_color_on_title(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# **Bold** Title\n- one\n- two")

    result = tools["EditShape"](path="deck.pptx", slide=1, shape_index=0, text_color="2563EB")
    assert result["written"] == {"text_color": "2563EB"}

    prs = Presentation(tmp_path / "deck.pptx")
    title = prs.slides[0].shapes.title
    for paragraph in title.text_frame.paragraphs:
        for run in paragraph.runs:
            assert str(run.font.color.rgb) == "2563EB"


def test_edit_pptx_shape_text_color_does_not_touch_text_content(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- one\n- two")

    tools["EditShape"](path="deck.pptx", slide=1, shape_index=0, text_color="2563EB")

    prs = Presentation(tmp_path / "deck.pptx")
    slide = prs.slides[0]
    assert slide.shapes.title.text == "Title"
    text = tools["ReadPresentation"](path="deck.pptx", slide=1)
    assert "one" in text
    assert "two" in text


def test_edit_pptx_shape_rejects_text_color_on_a_table(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    content = "# Table\n| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    tools["WritePresentation"](path="deck.pptx", content=content)

    shapes = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    table_index = next(s["index"] for s in shapes if s["is_table"])
    with pytest.raises(ValueError, match="no text to color"):
        tools["EditShape"](path="deck.pptx", slide=1, shape_index=table_index, text_color="2563EB")


def test_edit_pptx_shape_rejects_bad_text_color(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet")
    with pytest.raises(ValueError, match="6-hex-digit color"):
        tools["EditShape"](path="deck.pptx", slide=1, shape_index=0, text_color="#2563EB")


def test_list_pptx_shapes_describes_gradient_fill(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx", content="layout: icon-list\n# Icons\n- [A] alpha\n"
    )
    tools["EditShape"](
        path="deck.pptx", slide=1, shape_index=1, fill_color="0F172A", fill_color_2="38BDF8"
    )

    shapes = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"]
    fill = shapes[1]["fill"]
    assert fill == {"type": "gradient", "colors": ["#0F172A", "#38BDF8"], "angle": 90.0}


# --- Changing one property keeps the others ---

_NS = (
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
_ALPHA = '<a:alpha val="35000"/>'


def _gradient(*stops: tuple[int, str, str], shape: str = '<a:lin ang="0" scaled="1"/>') -> str:
    inner = "".join(
        f'<a:gs pos="{at}"><a:srgbClr val="{colour}">{extra}</a:srgbClr></a:gs>'.replace(
            '"></a:srgbClr>', '"/>'
        )
        for at, colour, extra in stops
    )
    return f'<a:gradFill rotWithShape="0"><a:gsLst>{inner}</a:gsLst>{shape}</a:gradFill>'


def _solid(colour: str, extra: str = "") -> str:
    colour = f'<a:srgbClr val="{colour}">{extra}</a:srgbClr>'.replace('"></a:srgbClr>', '"/>')
    return f"<a:solidFill>{colour}</a:solidFill>"


_RADIAL = '<a:path path="circle"><a:fillToRect l="50000" t="50000" r="50000" b="50000"/></a:path>'


def _styled_deck(folder: Path, fill: str = "", *, count: int = 2) -> Path:
    """Shapes with a theme style, a line, an effect and text, each with the fill given."""
    from lxml import etree
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.oxml.ns import qn

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for number in range(count):
        shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, number * 2_000_000, 0, 1_828_800, 914_400
        )
        shape.text = f"Box {number}"
        if fill:
            node = etree.fromstring(f"<a:x {_NS}>{fill}</a:x>")[0]
            shape._element.spPr.find(qn("a:prstGeom")).addnext(node)
    path = folder / "deck.pptx"
    prs.save(path)
    return path


def _slide_xml(path: Path) -> str:
    from lxml import etree
    from pptx import Presentation

    return etree.tostring(Presentation(path).slides[0].shapes._spTree).decode()


def _edit(path: Path, tool: str = "EditShape", **arguments: Any) -> dict[str, Any]:
    tools: Any = _tools_by_name(path.parent)
    return tools[tool](path=path.name, slide=1, **arguments)


@pytest.mark.parametrize("writer", ["app", "engine"])
@pytest.mark.parametrize(
    "before,after",
    [
        (_solid("112233"), _solid("4472C4")),
        (_solid("112233", _ALPHA), _solid("4472C4", _ALPHA)),
        (
            '<a:solidFill><a:schemeClr val="accent2"><a:lumMod val="50000"/>'
            f"{_ALPHA}</a:schemeClr></a:solidFill>",
            _solid("4472C4", _ALPHA),
        ),
        (_gradient((0, "111111", _ALPHA), (100000, "222222", _ALPHA)), _solid("4472C4", _ALPHA)),
        (_gradient((0, "111111", ""), (100000, "222222", "")), _solid("4472C4")),
        ("<a:noFill/>", _solid("4472C4")),
        ("", _solid("4472C4")),
    ],
)
def test_a_new_fill_colour_keeps_the_opacity(
    tmp_path: Path, writer: str, before: str, after: str
) -> None:
    path = _styled_deck(tmp_path, before)
    old = _slide_xml(path)

    if writer == "app":
        assert _edit(path, shape_index=0, fill_color="4472c4")["receipt"]["collateral"] == []
    else:
        from coscribe_pptx import EditOperation, edit_deck, inspect_deck

        data = path.read_bytes()
        deck = inspect_deck(data)
        page = deck.slides[0]
        fill = EditOperation(page.id, "fill", page.objects[0].id, "#4472C4")
        path.write_bytes(edit_deck(data, deck.revision, [fill]).data)

    geometry = "</a:prstGeom>"
    assert _slide_xml(path) == old.replace(geometry + before, geometry + after, 1)


@pytest.mark.parametrize(
    "fill",
    [
        _solid("4472C4", _ALPHA),
        f'<a:solidFill><a:schemeClr val="accent1">{_ALPHA}</a:schemeClr></a:solidFill>',
    ],
)
def test_the_colour_it_already_has_changes_nothing(tmp_path: Path, fill: str) -> None:
    from pptx import Presentation

    path = _styled_deck(tmp_path, fill)
    old = _slide_xml(path)
    accent = "4472C4"
    if "schemeClr" in fill:
        shape = Presentation(path).slides[0].shapes[0]
        master = shape.part.slide.slide_layout.slide_master.part
        theme = next(r.target_part for r in master.rels.values() if r.reltype.endswith("/theme"))
        accent = theme.blob.decode().split("<a:accent1>")[1].split('val="')[1][:6]
    receipt = _edit(path, shape_index=0, fill_color=accent)["receipt"]
    assert _slide_xml(path) == old and receipt["requested"] == []


@pytest.mark.parametrize("layer", ["slide", "layout"])
@pytest.mark.parametrize("override", ["mapping", "theme"])
def test_a_slide_with_other_theme_colours_gets_the_colour_it_asks_for(
    tmp_path: Path, layer: str, override: str
) -> None:
    from lxml import etree
    from pptx import Presentation
    from pptx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    from pptx.oxml.ns import qn

    path = _styled_deck(tmp_path, '<a:solidFill><a:schemeClr val="accent1"/></a:solidFill>')
    prs = Presentation(path)
    slide = prs.slides[0]
    owner = slide if layer == "slide" else slide.slide_layout
    theme = slide.slide_layout.slide_master.part.part_related_by(RELATIONSHIP_TYPE.THEME)
    accent = theme.blob.decode().split("<a:accent1>")[1].split('val="')[1][:6]
    if override == "mapping":
        names = "bg1 tx1 bg2 tx2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink"
        slots = names.replace("bg", "lt").replace("tx", "dk").replace("accent1", "accent2", 1)
        pairs = zip(names.split(), slots.split(), strict=True)
        mapping = " ".join(f'{name}="{slot}"' for name, slot in pairs)
        holder = owner.element.find(qn("p:clrMapOvr"))
        for child in list(holder):
            holder.remove(child)
        holder.append(etree.fromstring(f"<a:overrideClrMapping {_NS} {mapping}/>"))
    else:
        scheme = theme.blob.decode().split("<a:clrScheme")[1].split("</a:clrScheme>")[0]
        blob = f"<a:themeOverride {_NS}><a:clrScheme{scheme}</a:clrScheme></a:themeOverride>"
        part = Part(
            PackURI("/ppt/theme/themeOverride1.xml"),
            CONTENT_TYPE.OFC_THEME_OVERRIDE,
            prs.part.package,
            blob.replace(accent, "00FF00").encode(),
        )
        owner.part.relate_to(part, RELATIONSHIP_TYPE.THEME_OVERRIDE)
    prs.save(path)
    receipt = _edit(path, shape_index=0, fill_color=accent)["receipt"]
    assert _solid(accent) in _slide_xml(path) and receipt["requested"]


def test_one_colour_for_a_gradient_that_fades_out_is_refused(tmp_path: Path) -> None:
    fill = _gradient((0, "111111", ""), (100000, "111111", '<a:alpha val="0"/>'))
    path = _styled_deck(tmp_path, fill)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="Give two colours"):
        _edit(path, shape_index=0, fill_color="FF0000")
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "before",
    [
        "",
        _solid("112233"),
        _gradient((0, "111111", ""), (100000, "222222", "")),
        _gradient((0, "111111", ""), (30000, "222222", ""), (100000, "00FF00", "")),
        _gradient((100000, "00FF00", ""), (0, "111111", "")),
        _gradient((0, "111111", ""), (100000, "222222", ""), shape=_RADIAL),
    ],
)
def test_a_two_colour_gradient_has_exactly_these_colours(tmp_path: Path, before: str) -> None:
    from pptx import Presentation

    path = _styled_deck(tmp_path, before)
    arguments = dict(fill_color="FF0000", fill_color_2="0000FF", gradient_angle=0)
    result = _edit(path, shape_index=0, **arguments)

    fill = Presentation(path).slides[0].shapes[0].fill
    stops = [(stop.position, str(stop.color.rgb)) for stop in fill.gradient_stops]
    assert stops == [(0.0, "FF0000"), (1.0, "0000FF")]
    assert fill.gradient_angle == 0
    assert result["receipt"]["requested"] == ["fill slide 1 shape 2"]
    # The same request again finds nothing to do.
    again = _slide_xml(path)
    assert _edit(path, shape_index=0, **arguments)["receipt"]["requested"] == []
    assert _slide_xml(path) == again


def test_a_gradient_keeps_the_opacity_of_each_end(tmp_path: Path) -> None:
    fill = _gradient((0, "111111", _ALPHA), (50000, "555555", ""), (100000, "222222", ""))
    path = _styled_deck(tmp_path, fill)
    _edit(path, shape_index=0, fill_color="FF0000", fill_color_2="0000FF")
    ends = _gradient((0, "FF0000", _ALPHA), (100000, "0000FF", ""), shape="")
    assert ends.split("<a:gsLst>")[1].split("</a:gsLst>")[0] in _slide_xml(path)


def test_a_text_colour_reaches_page_numbers_and_dates(tmp_path: Path) -> None:
    from lxml import etree

    path = _styled_deck(tmp_path)
    prs, paragraph = _first_paragraph(path)
    for kind in ("slidenum", "datetime1"):
        field = f'<a:fld {_NS} id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="{kind}">'
        look = f'<a:rPr lang="en-US">{_solid("000000", _ALPHA)}</a:rPr>'
        paragraph.append(etree.fromstring(f"{field}{look}<a:t>1</a:t></a:fld>"))
    prs.save(path)

    result = _edit(path, shape_index=0, text_color="FFFFFF")

    assert _slide_xml(path).count(_solid("FFFFFF", _ALPHA)) == 2
    assert _slide_xml(path).count('val="FFFFFF"') == 3
    assert result["written"]["text_color"] == "FFFFFF"
    assert result["receipt"]["requested"] == ["text_color slide 1 shape 2"]
    assert _edit(path, shape_index=0, text_color="FFFFFF")["receipt"]["requested"] == []


def _first_paragraph(path: Path) -> tuple[Any, Any]:
    from pptx import Presentation

    prs = Presentation(path)
    return prs, prs.slides[0].shapes[0].text_frame.paragraphs[0]._p


def test_the_reported_position_written_back_changes_nothing(tmp_path: Path) -> None:
    from pptx import Presentation

    path = _styled_deck(tmp_path)
    prs = Presentation(path)
    shape = prs.slides[0].shapes[0]
    shape.left, shape.top, shape.width, shape.height = 914_411, 123_457, 1_828_811, 700_001
    prs.save(path)
    tools: Any = _tools_by_name(tmp_path)
    info = tools["ListShapes"](path="deck.pptx", slide=1)["shapes"][0]
    keys = ("left_in", "top_in", "width_in", "height_in")
    before = _slide_xml(path)

    receipt = _edit(path, shape_index=0, **{k: info[k] for k in keys})["receipt"]

    assert _slide_xml(path) == before and receipt["requested"] == []


def test_moving_a_placeholder_keeps_the_size_its_layout_gives_it(tmp_path: Path) -> None:
    from pptx import Presentation

    prs = Presentation()
    title = prs.slides.add_slide(prs.slide_layouts[0]).shapes.title
    title.text = "Inherited"
    size = (title.width, title.height, title.top)
    prs.save(tmp_path / "deck.pptx")

    receipt = _edit(tmp_path / "deck.pptx", shape_index=0, left_in=2.0)["receipt"]

    title = Presentation(tmp_path / "deck.pptx").slides[0].shapes.title
    assert title.left == 1_828_800 and (title.width, title.height, title.top) == size
    assert receipt["collateral"] == []


# --- CopyShapeFormat ---


def _model_and_target(folder: Path, model_style: bool, target_style: bool) -> Path:
    """Two shapes that differ in every reference of their style, in fill, line and link."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.oxml.ns import qn

    path = _styled_deck(folder)
    prs = Presentation(path)
    model, target = prs.slides[0].shapes
    style = model._element.find(qn("p:style"))
    for tag, idx in (("lnRef", "1"), ("fillRef", "3"), ("effectRef", "2"), ("fontRef", "major")):
        style.find(qn(f"a:{tag}")).set("idx", idx)
        style.find(qn(f"a:{tag}"))[0].set("val", "accent5")
    run = model.text_frame.paragraphs[0].runs[0]
    run.font.size, run.font.bold = 381_000, True
    run.hyperlink.address = "https://example.com/model"
    target.line.color.rgb = RGBColor(0, 0, 255)
    target.fill.solid()
    target.fill.fore_color.rgb = RGBColor(255, 215, 0)
    for shape, keep in ((model, model_style), (target, target_style)):
        if not keep:
            shape._element.remove(shape._element.find(qn("p:style")))
    prs.save(path)
    return path


def _parts_of(path: Path) -> dict[str, str]:
    """The target shape by the part of its look that each element belongs to."""
    from lxml import etree
    from pptx import Presentation
    from pptx.oxml.ns import qn

    element = Presentation(path).slides[0].shapes[1]._element
    props, style = element.spPr, element.find(qn("p:style"))
    names = dict(
        size="a:xfrm", shape="a:prstGeom", line="a:ln", effect="a:effectLst",
    )  # fmt: skip
    found = {part: props.find(qn(tag)) for part, tag in names.items()}
    found["fill"] = props.find(qn("a:solidFill"))
    found["text"] = element.find(qn("p:txBody"))
    references = dict(line="lnRef", fill="fillRef", effect="effectRef", text="fontRef")
    result = {}
    for part, node in found.items():
        tag = references.get(part)
        reference = style.find(qn(f"a:{tag}")) if style is not None and tag else None
        if reference is not None and reference.get("idx") in ("0", "none"):
            reference = None
        result[part] = "".join(
            etree.tostring(n).decode() if n is not None else "" for n in (node, reference)
        )
    return result


@pytest.mark.parametrize("target_style", [True, False])
@pytest.mark.parametrize("model_style", [True, False])
@pytest.mark.parametrize("part", ["size", "shape", "fill", "line", "text"])
def test_copying_one_part_of_a_look_leaves_the_others(
    tmp_path: Path, part: str, model_style: bool, target_style: bool
) -> None:
    path = _model_and_target(tmp_path, model_style, target_style)
    before = _parts_of(path)

    receipt = _edit(path, "CopyShapeFormat", source="0", targets=["1"], parts=[part])["receipt"]

    after = _parts_of(path)
    assert {k: v for k, v in after.items() if k != part} == {
        k: v for k, v in before.items() if k != part
    }
    assert receipt["collateral"] == []
    assert "hlinkClick" not in after["text"]
    if part in ("fill", "text"):
        assert after[part] != before[part]
        assert ("accent5" in after[part]) is model_style


def test_copying_a_text_format_keeps_the_targets_own_link(tmp_path: Path) -> None:
    from pptx import Presentation

    path = _model_and_target(tmp_path, True, True)
    prs = Presentation(path)
    target = prs.slides[0].shapes[1].text_frame.paragraphs[0].runs[0]
    target.hyperlink.address = "https://example.com/own"
    prs.save(path)

    _edit(path, "CopyShapeFormat", source="0", targets=["1"], parts=["text"])

    run = Presentation(path).slides[0].shapes[1].text_frame.paragraphs[0].runs[0]
    assert run.hyperlink.address == "https://example.com/own"
    assert run.font.bold is True and run.font.size == 381_000
