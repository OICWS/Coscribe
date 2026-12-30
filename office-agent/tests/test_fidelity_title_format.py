"""Preserve title formatting independently of the replacement's run boundaries."""

from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

from evals.preservation import preservation
from evals.tasks import Expect, Task


@pytest.mark.parametrize("explicit", [False, True], ids=["inherited", "explicit"])
@pytest.mark.parametrize("damage", ["font size", "colour", None])
def test_title_replacement_with_equivalent_runs(
    tmp_path: Path, explicit: bool, damage: str | None
) -> None:
    source, answer = tmp_path / "before.pptx", tmp_path / "after.pptx"
    deck = Presentation()
    # Exercise both centred and ordinary title placeholders.
    slide = deck.slides.add_slide(deck.slide_layouts[1 if explicit else 0])
    title = slide.shapes.title
    title.text = "Draft plan"
    paragraph = title.text_frame.paragraphs[0]
    first = paragraph.runs[0]
    if explicit:
        first.font.size = Pt(36)
        first.font.color.rgb = RGBColor(32, 56, 90)
    deck.save(source)

    first.text = "Annual "
    second = paragraph.add_run()
    second.text = "plan"
    if explicit:
        second.font.size = Pt(36)
        second.font.color.rgb = RGBColor(32, 56, 90)
    if damage == "font size":
        second.font.size = Pt(9)
    elif damage == "colour":
        second.font.color.rgb = RGBColor(255, 0, 0)
    deck.save(answer)

    task = Task(
        "rename",
        tmp_path,
        "Replace the title words only.",
        [source],
        Expect(
            [["Annual plan"]],
            1,
            1,
            original=source.name,
            may_change=["Draft plan"],
            absent=["Draft plan"],
        ),
        edit_checks=("facts", "pages"),
    )
    kept = preservation(task, answer)["preservation"]
    assert kept["changed"] == (
        {f"title {damage} slide 1 shape {title.shape_id}": 1} if damage else {}
    )
    assert kept["collateral_changes"] == int(damage is not None)
