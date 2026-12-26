"""The template description should name the background of each example slide."""

from pathlib import Path

import pytest
from coscribe_pptx.template import describe
from pptx import Presentation
from pptx.dml.color import RGBColor


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("layout", "#102345"),
        ("slide", "#CCDD22"),
        ("master", "#FFFFFF"),
        ("gradient", ["#114477", "#229944"]),
        ("no-fill", None),
    ],
)
def test_example_background_inheritance(tmp_path: Path, case: str, expected: object) -> None:
    prs = Presentation()
    master_fill = prs.slide_masters[0].background.fill
    master_fill.solid()
    master_fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
    layout = prs.slide_layouts[6]
    if case in {"layout", "slide"}:
        fill = layout.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string("102345")
    elif case == "gradient":
        fill = layout.background.fill
        fill.gradient()
        for stop, rgb in zip(fill.gradient_stops, ["114477", "229944"], strict=True):
            stop.color.rgb = RGBColor.from_string(rgb)
    elif case == "no-fill":
        layout.background.fill.background()
    slide = prs.slides.add_slide(layout)
    if case == "slide":
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string("CCDD22")
    prs.slides.add_slide(prs.slide_layouts[5])
    path = tmp_path / "brand.pptx"
    prs.save(path)
    original = path.read_bytes()

    description = describe(path)
    assert description["background"] == "#FFFFFF"
    examples = description["example_slides"]
    assert isinstance(examples, list)
    assert [example["background"] for example in examples] == [expected, "#FFFFFF"]
    assert path.read_bytes() == original
