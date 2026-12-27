"""Reading one slide preserves its title without borrowing another slide's contents."""

from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

from coscribe.tools import build_file_tools, build_presentation_tools


def test_read_selected_slide_keeps_its_title_without_a_heading(tmp_path: Path) -> None:
    path = tmp_path / "briefing.pptx"
    deck = Presentation()
    title_only = deck.slides.add_slide(deck.slide_layouts[0])
    title_only.shapes.title.text = "决策：暂缓发布"
    body_slide = deck.slides.add_slide(deck.slide_layouts[1])
    body_slide.shapes.title.text = "Corrective action"
    body_slide.placeholders[1].text = "Repeat the export check."
    plain_slide = deck.slides.add_slide(deck.slide_layouts[6])
    plain_slide.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text = "Body only"
    section = deck.slides.add_slide(deck.slide_layouts[2])
    heading = section.shapes.title
    heading.text = "Next "
    heading.text_frame.paragraphs[0].add_run().text = "phase"
    section.placeholders[1].text = "Section details"
    heading.element.xpath(".//p:cNvPr")[0].set("id", "49")
    section.shapes._spTree.append(heading.element)
    deck.save(str(path))
    original = path.read_bytes()
    tools = build_file_tools(tmp_path, office_tools=build_presentation_tools(tmp_path))
    read = next(tool for tool in tools if tool.__name__ == "Read")

    overview = read(path=path.name)
    assert "## 决策：暂缓发布" in overview and "## Corrective action" in overview
    divider = read(path=path.name, slide=1)
    assert divider.strip() == "决策：暂缓发布"
    detail = read(path=path.name, slide=2)
    assert detail.splitlines() == ["Corrective action", "- Repeat the export check."]
    assert read(path=path.name, slide=3).strip() == "- Body only"
    assert read(path=path.name, slide=4).splitlines() == ["Next phase", "- Section details"]
    assert overview.count("## Next phase") == 1
    assert path.read_bytes() == original
