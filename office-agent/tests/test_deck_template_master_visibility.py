"""Preview visibility for the two OOXML spellings of each boolean."""

from io import BytesIO

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches

from coscribe.tools.office.pptx.engine.view_template import underlay


@pytest.mark.parametrize("owner", ["slide", "layout"])
@pytest.mark.parametrize("value", [None, "1", "true", "0", "false"])
def test_template_underlay_respects_show_master_shapes(owner: str, value: str | None) -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    layout = slide.slide_layout
    master = layout.slide_master
    for target, color, shape_id in [(master, "CC0022", "91"), (layout, "11AADD", "92")]:
        marker = slide.shapes.add_shape(1, 0, 0, Inches(1), Inches(1))
        marker.fill.solid()
        marker.fill.fore_color.rgb = RGBColor.from_string(color)
        marker.element.xpath(".//p:cNvPr")[0].set("id", shape_id)
        target.shapes._spTree.append(marker.element)
    local = slide.shapes.add_shape(1, 0, 0, Inches(1), Inches(1))
    local.fill.solid()
    local.fill.fore_color.rgb = RGBColor.from_string("287632")
    if value is not None:
        (slide if owner == "slide" else layout).element.set("showMasterSp", value)
    result = BytesIO()
    prs.save(result)
    reopened = Presentation(BytesIO(result.getvalue())).slides[0]

    svg = underlay(reopened, [reopened.shapes[0].element], 9525)

    hidden = value in ("0", "false")
    assert ('fill="#CC0022"' in svg) == (not hidden)
    assert ('fill="#11AADD"' in svg) == (owner == "layout" or not hidden)
    assert 'fill="#287632"' in svg
