"""Every slide a `---` line opens is a slide, and every heading of an outline is on its slide."""

from pathlib import Path

import pytest
from pptx import Presentation

from .helpers import _tools_by_name

LINE_ENDINGS = ["\n", "\r\n", "\r"]


def _slides(path: Path) -> list[str]:
    seen = []
    for slide in Presentation(str(path)).slides:
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                texts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                texts += [cell.text for row in shape.table.rows for cell in row.cells]
        seen.append("\n".join(texts))
    return seen


@pytest.mark.parametrize("eol", [*LINE_ENDINGS, "mixed"])
@pytest.mark.parametrize("tool", ["WritePresentation", "FillTemplate"])
def test_a_slide_starts_at_each_separator_line(tmp_path: Path, tool: str, eol: str) -> None:
    tools = _tools_by_name(tmp_path)
    lines = [
        "---",
        "# One",
        "- a---b",
        "---",
        "# Two",
        "- c",
        "",
        "---",
        "",
        "# Three",
        "- d",
        "---",
    ]
    ends = [eol] * len(lines) if eol != "mixed" else LINE_ENDINGS * len(lines)
    content = "".join(line + end for line, end in zip(lines, ends, strict=False))
    more = {}
    if tool == "FillTemplate":
        more = {"template_id": "minimal-light"}
    tools[tool](path="deck.pptx", content=content, **more)
    slides = _slides(tmp_path / "deck.pptx")
    assert [slide.split("\n")[0] for slide in slides] == ["One", "Two", "Three"]
    assert "a---b" in slides[0]


OUTLINES = {
    "bullets": "# Title\n- before\n\n## Risks\n- after",
    "two headings": "# Title\n## Risks\n### Owners\n- after",
    "table": "# Title\n## Risks\n\n| a | b |\n| --- | --- |\n| 1 | 2 |",
    "icon-list": "layout: icon-list\n# Title\n- before\n\n## Risks\n- after",
    "stat-callout": "layout: stat-callout\n# Title\n- 42%: before\n\n## Risks\n- 7%: after",
    "two-column": "layout: two-column\n# Title\n- before\n\n## Risks\n- after\n|||\n## Owners\n- x",
}


@pytest.mark.parametrize("name", OUTLINES)
def test_a_heading_below_the_title_is_on_the_slide_or_refused(tmp_path: Path, name: str) -> None:
    outline = OUTLINES[name]
    path = tmp_path / "deck.pptx"
    try:
        _tools_by_name(tmp_path)["WritePresentation"](path="deck.pptx", content=outline)
    except ValueError:
        assert not path.exists()
        return
    (slide,) = _slides(path)
    words = [word for word in ("Title", "Risks", "Owners", "before", "after") if word in outline]
    assert [word for word in words if slide.count(word) != 1] == []


def test_a_template_slide_keeps_a_second_heading_in_its_place(tmp_path: Path) -> None:
    content = "# Open\n---\n# Title\n- before\n\n## R&D *now*\n- after\n---\n# Close"
    _tools_by_name(tmp_path)["FillTemplate"](
        template_id="minimal-light", path="deck.pptx", content=content
    )
    _, slide, _ = _slides(tmp_path / "deck.pptx")
    assert slide.strip().split("\n") == ["Title", "before", "R&D now", "after"]
