from pathlib import Path
from typing import Any

import pytest

from .helpers import (
    _tools_by_name,
)

# --- ListSlideOptions("icons") / AddIcon (Tier 1 #3: bundled Lucide icons) ---


def test_list_pptx_icons_returns_a_sorted_nonempty_list_of_known_names(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    names = tools["ListSlideOptions"]("icons")
    assert names == sorted(names)
    assert len(names) > 30
    assert "check" in names
    assert "trending-up" in names


def test_add_pptx_icon_inserts_a_square_picture_at_the_given_position(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    result = tools["AddIcon"](
        path="deck.pptx",
        slide=1,
        icon_name="check",
        left_in=2.0,
        top_in=3.0,
        size_in=1.25,
    )
    assert result["icon_name"] == "check"

    prs = Presentation(str(tmp_path / "deck.pptx"))
    shapes = list(prs.slides[0].shapes)
    icon = shapes[-1]
    assert icon.shape_type == 13  # PICTURE
    assert icon.left == Inches(2.0)
    assert icon.top == Inches(3.0)
    assert icon.width == Inches(1.25)
    assert icon.height == Inches(1.25)


def test_add_pptx_icon_recolors_to_the_requested_color(tmp_path: Path) -> None:
    from io import BytesIO

    from PIL import Image
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    tools["AddIcon"](path="deck.pptx", slide=1, icon_name="check", color="38BDF8")

    prs = Presentation(str(tmp_path / "deck.pptx"))
    icon = list(prs.slides[0].shapes)[-1]
    img = Image.open(BytesIO(icon.image.blob)).convert("RGBA")
    bbox = img.getbbox()
    assert bbox is not None
    # Find one solidly-opaque pixel (avoid anti-aliased edges) and check
    # its RGB matches the requested color exactly.
    found = None
    for y in range(bbox[1], bbox[3]):
        for x in range(bbox[0], bbox[2]):
            pixel = img.getpixel((x, y))
            if pixel[3] == 255:
                found = pixel
                break
        if found:
            break
    assert found is not None
    assert found[:3] == (0x38, 0xBD, 0xF8)


def test_add_pptx_icon_default_color_is_applied_when_omitted(tmp_path: Path) -> None:
    from io import BytesIO

    from PIL import Image
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    tools["AddIcon"](path="deck.pptx", slide=1, icon_name="check")

    prs = Presentation(str(tmp_path / "deck.pptx"))
    icon = list(prs.slides[0].shapes)[-1]
    img = Image.open(BytesIO(icon.image.blob)).convert("RGBA")
    bbox = img.getbbox()
    assert bbox is not None


def test_add_pptx_icon_rejects_unknown_icon_name(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    with pytest.raises(ValueError, match="Unknown icon"):
        tools["AddIcon"](path="deck.pptx", slide=1, icon_name="not-a-real-icon")


def test_add_pptx_icon_rejects_bad_color(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    with pytest.raises(ValueError, match="6-hex-digit color"):
        tools["AddIcon"](path="deck.pptx", slide=1, icon_name="check", color="#38BDF8")


def test_add_pptx_icon_rejects_out_of_range_slide(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    with pytest.raises(ValueError, match="out of range"):
        tools["AddIcon"](path="deck.pptx", slide=2, icon_name="check")


def _solid_opaque_pixel(img: Any) -> tuple[int, int, int, int]:
    """First solidly-opaque pixel (avoid anti-aliased edges), matching
    the same avoid-edge-pixels pattern AddIcon's own recolor test
    already uses."""
    bbox = img.getbbox()
    assert bbox is not None
    for y in range(bbox[1], bbox[3]):
        for x in range(bbox[0], bbox[2]):
            pixel = img.getpixel((x, y))
            if pixel[3] == 255:
                return pixel
    raise AssertionError("no solidly-opaque pixel found")


def test_recolor_pptx_icon_changes_pixel_color_in_place(tmp_path: Path) -> None:
    from io import BytesIO

    from PIL import Image
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    tools["AddIcon"](path="deck.pptx", slide=1, icon_name="check", color="1F2937")

    result = tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=2, color="c2410c")
    assert result == {
        "path": "deck.pptx",
        "slide": 1,
        "shape_index": 2,
        "color": "C2410C",
        "receipt": {
            "requested": ["image slide 1 shape 4"],
            "allowed_consequences": ["ppt/media/image2.png", "ppt/slides/_rels/slide1.xml.rels"],
            "collateral": [],
        },
        "preview_path": None,
        "preview_skipped_reason": "no state_dir configured",
    }

    prs = Presentation(str(tmp_path / "deck.pptx"))
    icon = list(prs.slides[0].shapes)[2]
    img = Image.open(BytesIO(icon.image.blob)).convert("RGBA")
    assert _solid_opaque_pixel(img)[:3] == (0xC2, 0x41, 0x0C)


def test_recolor_pptx_icon_position_and_size_are_untouched(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    tools["AddIcon"](
        path="deck.pptx", slide=1, icon_name="check", left_in=2.0, top_in=3.0, size_in=1.5
    )
    before = Presentation(str(tmp_path / "deck.pptx"))
    icon_before = list(before.slides[0].shapes)[2]
    left, top = icon_before.left, icon_before.top
    width, height = icon_before.width, icon_before.height

    tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=2, color="C2410C")

    after = Presentation(str(tmp_path / "deck.pptx"))
    icon_after = list(after.slides[0].shapes)[2]
    assert (icon_after.left, icon_after.top, icon_after.width, icon_after.height) == (
        left,
        top,
        width,
        height,
    )


def test_recolor_pptx_icon_works_on_an_already_recolored_icon(tmp_path: Path) -> None:
    from io import BytesIO

    from PIL import Image
    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    tools["AddIcon"](path="deck.pptx", slide=1, icon_name="check", color="1F2937")
    tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=2, color="C2410C")
    tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=2, color="0F6B5C")

    prs = Presentation(str(tmp_path / "deck.pptx"))
    icon = list(prs.slides[0].shapes)[2]
    img = Image.open(BytesIO(icon.image.blob)).convert("RGBA")
    assert _solid_opaque_pixel(img)[:3] == (0x0F, 0x6B, 0x5C)


def test_recolor_pptx_icon_survives_round_trip(tmp_path: Path) -> None:
    import warnings

    from pptx import Presentation

    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    tools["AddIcon"](path="deck.pptx", slide=1, icon_name="check")
    tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=2, color="C2410C")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        prs = Presentation(str(tmp_path / "deck.pptx"))

    from io import BytesIO

    from PIL import Image

    pictures = [shape for shape in prs.slides[0].shapes if shape.shape_type == 13]
    assert len(pictures) == 1
    icon = Image.open(BytesIO(pictures[0].image.blob)).convert("RGBA")
    visible = {rgba[:3] for _, rgba in icon.getcolors(icon.width * icon.height) or [] if rgba[3]}
    assert visible == {(0xC2, 0x41, 0x0C)}


def test_recolor_pptx_icon_rejects_non_picture_shape(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    with pytest.raises(ValueError, match="isn't a picture"):
        tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=1, color="C2410C")


def test_recolor_pptx_icon_rejects_bad_color(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")
    tools["AddIcon"](path="deck.pptx", slide=1, icon_name="check")

    with pytest.raises(ValueError, match="6-hex-digit color"):
        tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=2, color="#C2410C")


def test_recolor_pptx_icon_rejects_out_of_range_shape_index(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- bullet\n")

    with pytest.raises(ValueError, match="out of range"):
        tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=99, color="C2410C")


def test_recolor_pptx_icon_is_medium_risk_and_requires_approval(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["RecolorIcon"])
    assert metadata.risk_category == "WRITE_LOCAL"
    assert metadata.requires_approval is True


# --- An icon that PowerPoint shows as SVG ---

_SVG_HEAD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"'
_BADGE = (
    f"{_SVG_HEAD}><style>.a{{fill:#D00;stroke : red}} .b{{fill:none}}</style>"
    '<path class="a" d="M0 0h9v9z"/>'
    '<path fill="#cc0000" stroke="none" fill-opacity="0.5" d="M1 1h9"/>'
    '<path style="fill:rgb(200, 0, 0);stroke-width:2" d="M2 2h9"/><path d="M3 3h9"/></svg>'
)


def _svg_icons(tmp_path: Path, svg: str) -> Path:
    """Two pictures that share one bitmap and one SVG, as PowerPoint writes an inserted icon."""
    from lxml import etree
    from PIL import Image
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI

    Image.new("RGBA", (20, 20), (208, 0, 0, 255)).save(tmp_path / "icon.png")
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    part = Part(PackURI("/ppt/media/image9.svg"), "image/svg+xml", prs.part.package, svg.encode())
    rid = slide.part.relate_to(part, RT.IMAGE)
    for number in range(2):
        picture = slide.shapes.add_picture(str(tmp_path / "icon.png"), number * 999_999, 0)
        picture._element.blipFill.blip.append(
            etree.fromstring(
                '<a:extLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<a:ext uri="{96DAC541-7B7A-43D3-8B79-37D633B846F1}"><asvg:svgBlip '
                'xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main" xmlns:r='
                '"http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                f'r:embed="{rid}"/>'
                "</a:ext></a:extLst>"
            )
        )
    prs.save(tmp_path / "deck.pptx")
    return tmp_path / "deck.pptx"


def _svgs(path: Path) -> list[str | None]:
    from pptx import Presentation

    slide = Presentation(path).slides[0]
    found = []
    for shape in slide.shapes:
        rids = shape._element.xpath(".//*[local-name()='svgBlip']/@r:embed")
        found.append(slide.part.related_part(rids[0]).blob.decode() if rids else None)
    return found


def test_recolouring_an_icon_changes_the_svg_that_powerpoint_shows(tmp_path: Path) -> None:
    path = _svg_icons(tmp_path, _BADGE)
    tools: Any = _tools_by_name(tmp_path)

    receipt = tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=0, color="0055aa")[
        "receipt"
    ]

    recoloured, neighbour = _svgs(path)
    assert neighbour == _BADGE and receipt["collateral"] == []
    assert recoloured is not None
    assert ".a{fill:#0055AA;stroke : #0055AA} .b{fill:none}" in recoloured
    assert 'fill="#0055AA" stroke="none" fill-opacity="0.5"' in recoloured
    assert 'style="fill:#0055AA;stroke-width:2"' in recoloured
    # What names no colour is black in SVG, so the root names it.
    assert 'viewBox="0 0 24 24" fill="#0055AA"' in recoloured


@pytest.mark.parametrize(
    "inside",
    [
        '<image href="photo.png"/>',
        '<pattern id="p"/>',
        "<foreignObject/>",
        '<filter id="f"/>',
        '<path fill="rgba(1,2,3,.5)"/>',
        '<path fill="#11223344"/>',
        '<path style="fill:var(--brand)"/>',
    ],
)
def test_an_svg_that_one_colour_cannot_describe_is_refused(tmp_path: Path, inside: str) -> None:
    path = _svg_icons(tmp_path, f"{_SVG_HEAD}>{inside}</svg>")
    before = path.read_bytes()
    tools: Any = _tools_by_name(tmp_path)
    with pytest.raises(ValueError, match="ReplaceImage instead"):
        tools["RecolorIcon"](path="deck.pptx", slide=1, shape_index=0, color="0055AA")
    assert path.read_bytes() == before


def test_a_replaced_image_does_not_go_on_showing_the_old_svg(tmp_path: Path) -> None:
    from PIL import Image

    path = _svg_icons(tmp_path, _BADGE)
    Image.new("RGB", (20, 20), "blue").save(tmp_path / "new.png")
    tools: Any = _tools_by_name(tmp_path)

    receipt = tools["ReplaceImage"](path="deck.pptx", slide=1, shape_index=0, image_path="new.png")[
        "receipt"
    ]

    assert _svgs(path) == [None, _BADGE] and receipt["requested"] == ["image slide 1 shape 2"]
