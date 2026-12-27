from pathlib import Path
from typing import cast

import pytest

from .helpers import (
    _tools_by_name,
)


def test_read_pptx_theme_colors_returns_all_12_stock_slots(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    result = tools["ReadThemeColors"](path="deck.pptx")
    assert result["path"] == "deck.pptx"
    colors = result["colors"]
    assert set(colors) == {
        "dk1",
        "lt1",
        "dk2",
        "lt2",
        "accent1",
        "accent2",
        "accent3",
        "accent4",
        "accent5",
        "accent6",
        "hlink",
        "folHlink",
    }
    # Stock python-pptx theme's own known default accent1.
    assert colors["accent1"] == "4F81BD"
    assert all(value is not None for value in colors.values())


def test_edit_pptx_theme_colors_changes_only_named_slots(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    before = tools["ReadThemeColors"](path="deck.pptx")["colors"]

    result = tools["EditThemeColors"](
        path="deck.pptx", colors="accent1=0F6B5C,accent2=C2410C,hlink=0F6B5C"
    )
    assert result["colors"] == {"accent1": "0F6B5C", "accent2": "C2410C", "hlink": "0F6B5C"}

    after = tools["ReadThemeColors"](path="deck.pptx")["colors"]
    assert after["accent1"] == "0F6B5C"
    assert after["accent2"] == "C2410C"
    assert after["hlink"] == "0F6B5C"
    # Every other slot is untouched.
    untouched = ("dk1", "lt1", "dk2", "lt2", "accent3", "accent4", "accent5", "accent6", "folHlink")
    for slot in untouched:
        assert after[slot] == before[slot]


def test_edit_pptx_theme_colors_applies_to_every_slide_master(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["EditThemeColors"](path="deck.pptx", colors="accent1=0F6B5C")

    prs = Presentation(tmp_path / "deck.pptx")
    for master in prs.slide_masters:
        theme_part = master.part.part_related_by(RT.THEME)
        assert b"0F6B5C" in theme_part.blob


def test_edit_pptx_theme_colors_survives_round_trip(tmp_path: Path) -> None:
    import warnings

    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    tools["EditThemeColors"](path="deck.pptx", colors="accent1=0F6B5C")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Presentation(str(tmp_path / "deck.pptx"))
    colors = cast("dict[str, object]", tools["ReadThemeColors"](path="deck.pptx")["colors"])
    assert colors["accent1"] == "0F6B5C"


def test_edit_pptx_theme_colors_on_real_bundled_template(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    content = "\n---\n".join(
        ["# Title\nSubtitle", "# First\n- a", "# Second\n- b", "# Closing\nThanks"]
    )
    tools["FillTemplate"](path="deck.pptx", template_id="bold-statement", content=content)

    tools["EditThemeColors"](path="deck.pptx", colors="accent1=0F6B5C")
    after = tools["ReadThemeColors"](path="deck.pptx")["colors"]
    assert after["accent1"] == "0F6B5C"


def test_edit_pptx_theme_colors_rejects_unknown_slot(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="Unknown theme color slot"):
        tools["EditThemeColors"](path="deck.pptx", colors="notaslot=FFFFFF")


def test_edit_pptx_theme_colors_rejects_bad_hex(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="6-hex-digit"):
        tools["EditThemeColors"](path="deck.pptx", colors="accent1=zzzzzz")


def test_edit_pptx_theme_colors_rejects_empty_colors(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")

    with pytest.raises(ValueError, match="must not be empty"):
        tools["EditThemeColors"](path="deck.pptx", colors="")


def test_edit_pptx_theme_colors_is_medium_risk_and_requires_approval(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["EditThemeColors"])
    assert metadata.risk_category == "WRITE_LOCAL"
    assert metadata.requires_approval is True


def test_read_pptx_theme_colors_is_low_risk(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["ReadThemeColors"])
    assert metadata.requires_approval is False


def test_read_pptx_design_reports_colors_fonts_sizes_and_layouts(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](
        path="deck.pptx",
        content="# Title\n- body",
        theme="bg=FFFFFF,text=111827,accent=0F6B5C,heading_font=Georgia,body_font=Calibri",
    )

    design = tools["ReadPresentationDesign"](path="deck.pptx")

    assert design["path"] == "deck.pptx"
    colors = cast(dict[str, str], design["colors"])
    assert colors["accent1"] == "0F6B5C" and colors["dk1"] == "111827"
    fonts = cast(dict[str, dict[str, str]], design["fonts"])
    assert fonts["heading"]["latin"] == "Georgia" and fonts["body"]["latin"] == "Calibri"
    sizes = cast(dict[str, dict[str, object]], design["text_sizes"])
    title = sizes["title"]
    # A 13.33 in wide slide is 960 pt, so a point is two pixels on a 1920 px slide.
    assert title["px_on_1920"] == round(cast(float, title["points"]) * 2)
    assert "Title Slide" in cast(list[str], design["layouts"])
    assert design["slide_size_inches"] == [13.33, 7.5]


def test_read_pptx_design_refuses_a_path_outside_the_workspace(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    with pytest.raises((PermissionError, ValueError, FileNotFoundError)):
        tools["ReadPresentationDesign"](path="../elsewhere.pptx")


def test_read_pptx_design_lists_a_layouts_logo_that_save_design_system_takes(
    tmp_path: Path,
) -> None:
    from PIL import Image
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.util import Inches

    from coscribe.tools import DesignSystemStore, build_design_system_tools

    Image.new("RGB", (60, 20), "#0F766E").save(tmp_path / "logo.png")
    prs = Presentation()
    layout = prs.slide_layouts[0]
    picture = prs.slides.add_slide(layout).shapes.add_picture(
        str(tmp_path / "logo.png"), Inches(0.5), Inches(0.5), Inches(1.5)
    )
    image = picture.part.related_part(picture._element.blip_rId)
    picture._element.blipFill.blip.rEmbed = layout.part.relate_to(image, RT.IMAGE)
    layout.shapes._spTree.append(picture._element)  # the layout draws it, not the slide
    prs.save(str(tmp_path / "template.pptx"))

    design = _tools_by_name(tmp_path)["ReadPresentationDesign"](path="template.pptx")

    [found] = cast(list[dict[str, object]], design["pictures"])
    assert found["on"] == ["layout 'Title Slide'"] and found["pixels"] == [60, 20]
    save = build_design_system_tools(tmp_path / "state", tmp_path)[0]
    made = save(name="Acme", assets=[{"file": found["file"], "kind": "logo", "note": "light"}])
    [asset] = DesignSystemStore(tmp_path / "state").get(made["id"])["assets"]
    assert asset["kind"] == "logo" and (asset["width"], asset["height"]) == (60, 20)


@pytest.mark.parametrize("depth", [1, 2])
@pytest.mark.parametrize("on_master", [False, True])
def test_read_pptx_design_finds_a_logo_in_a_group(
    tmp_path: Path, depth: int, on_master: bool
) -> None:
    from PIL import Image
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.util import Inches

    Image.new("RGB", (90, 30), "#0F766E").save(tmp_path / "logo.png")
    prs = Presentation()
    owner = prs.slide_master if on_master else prs.slide_layouts[0]
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    group = slide.shapes.add_group_shape()
    inner = group.shapes.add_group_shape() if depth == 2 else group
    picture = inner.shapes.add_picture(str(tmp_path / "logo.png"), 0, 0, Inches(1))
    image = picture.part.related_part(picture._element.blip_rId)
    picture._element.blipFill.blip.rEmbed = owner.part.relate_to(image, RT.IMAGE)
    if depth == 2:
        group.width, group.height = Inches(1), Inches(1)
    group.width *= 2  # the group is drawn twice as wide as what it holds
    owner.shapes._spTree.append(group._element)
    prs.save(str(tmp_path / "template.pptx"))

    design = _tools_by_name(tmp_path)["ReadPresentationDesign"](path="template.pptx")

    [found] = cast(list[dict[str, object]], design["pictures"])
    assert found["on"] == ["master" if on_master else "layout 'Title Slide'"]
    assert found["pixels"] == [90, 30]
    assert cast(list[int], found["shown_px_on_1920"])[0] == 384


@pytest.mark.parametrize(
    ("colour", "expected"),
    [
        ('<a:prstClr val="orange"/>', "FFA500"),
        ('<a:prstClr val="dkOrange"/>', "FF8C00"),
        ('<a:prstClr val="medBlue"/>', "0000CD"),
        ('<a:prstClr val="orange"><a:shade val="0"/></a:prstClr>', "000000"),
        ('<a:srgbClr val="00FF00"><a:shade val="50000"/></a:srgbClr>', "00BC00"),
        ('<a:srgbClr val="FF0000"><a:tint val="0"/></a:srgbClr>', "FFFFFF"),
        ('<a:srgbClr val="FF0000"><a:lumMod val="50000"/></a:srgbClr>', "800000"),
        ('<a:srgbClr val="FF0000"><a:lumOff val="25%"/></a:srgbClr>', "FF8080"),
        ('<a:srgbClr val="FF0000"><a:alpha val="50000"/></a:srgbClr>', "FF0000"),
        ('<a:srgbClr val="FF0000"><a:inv/></a:srgbClr>', None),
        ('<a:sysClr val="window" lastClr="112233"/>', "112233"),
        ('<a:sysClr val="window"/>', None),
    ],
)
def test_a_theme_colour_is_read_as_it_shows(
    tmp_path: Path, colour: str, expected: str | None
) -> None:
    from lxml import etree
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    prs = Presentation()
    theme = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    slot = root.find(f".//{{{a}}}accent1")
    slot[:] = [etree.fromstring(colour.replace("Clr ", f'Clr xmlns:a="{a}" ', 1))]
    theme._blob = etree.tostring(root)
    prs.save(str(tmp_path / "deck.pptx"))
    tools = _tools_by_name(tmp_path)

    read = [tools[name](path="deck.pptx") for name in ("ReadThemeColors", "ReadPresentationDesign")]
    assert [cast(dict[str, object], r["colors"])["accent1"] for r in read] == [expected] * 2


@pytest.mark.parametrize(
    ("written", "bold"),
    [("1", True), ("true", True), ("0", False), ("false", False), (None, False)],
)
def test_read_pptx_design_reads_every_way_to_write_bold(
    tmp_path: Path, written: str | None, bold: bool
) -> None:
    from pptx import Presentation

    prs = Presentation()
    for run in prs.slide_master.element.xpath("p:txStyles/*/a:lvl1pPr/a:defRPr"):
        run.attrib.pop("b", None)
        if written:
            run.set("b", written)
    prs.save(str(tmp_path / "deck.pptx"))
    design = _tools_by_name(tmp_path)["ReadPresentationDesign"](path="deck.pptx")
    sizes = cast(dict[str, dict[str, object]], design["text_sizes"])
    assert {size["bold"] for size in sizes.values()} == {bold}
