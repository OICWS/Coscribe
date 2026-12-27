"""A new slide based on an example keeps the example's choice to hide its master artwork."""

from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_pptx import compile_pages, compile_sections
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches


@pytest.mark.parametrize("source_type", ["svg", "html"])
def test_generated_example_preserves_master_visibility(tmp_path: Path, source_type: str) -> None:
    template, output = tmp_path / "brand.pptx", tmp_path / "handover.pptx"
    deck = Presentation()
    layout = deck.slide_layouts[6]
    flags = ["false", "1", None, "0", "true", " false ", " 0 ", "\ttrue\r\n", "\n1\t", " true "]
    for index, flag in enumerate(flags):
        slide = deck.slides.add_slide(layout)
        if flag is not None:
            slide.element.set("showMasterSp", flag)
        if index == 0:
            logo = slide.shapes.add_shape(MSO_SHAPE.OVAL, 0, 0, Inches(1), Inches(1))
            logo.name = "Master logo"
            layout.slide_master.shapes._spTree.append(logo.element)
        mark = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(2), 0, Inches(1), Inches(1))
        mark.name = f"Local mark {index}"
    deck.save(template)
    original = template.read_bytes()

    # A plain layout-based page after the examples must not inherit the last example's flag.
    order = [3, 1, 4, 2, 5, 7, 8, 9, 6, 0]
    sources = []
    for i in [*order, None]:
        ref = f'data-template-slide="{i + 1}"' if i is not None else 'data-layout="Blank"'
        if source_type == "svg":
            text = (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 720" {ref}>'
                '<text id="title" x="250" y="250">Handover</text></svg>'
            )
        else:
            text = (
                f'<section {ref}><h1 id="title" '
                'style="left:250px;top:250px;width:350px;height:90px">Handover</h1></section>'
            )
        sources.append((f"{len(sources)}.{source_type}", text))
    compile_source = compile_pages if source_type == "svg" else compile_sections
    report = compile_source(sources, output, template=template)
    assert report.ok, report.errors()

    slides = list(Presentation(output).slides)
    assert [s.element.get("showMasterSp") for s in slides] == [*(flags[i] for i in order), None]
    for slide, i in zip(slides[:-1], order, strict=True):
        assert [s.name for s in slide.shapes] == [f"Local mark {i}", "title"]
    assert [s.name for s in slides[-1].shapes] == ["title"]
    with ZipFile(template) as before, ZipFile(output) as after:
        for name in before.namelist():
            if name.startswith(("ppt/slideLayouts/", "ppt/slideMasters/")):
                assert after.read(name) == before.read(name)
    assert template.read_bytes() == original
