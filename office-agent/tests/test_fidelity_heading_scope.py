"""A declared heading promotion authorizes only the selected paragraph's style."""

from pathlib import Path

import pytest
from docx import Document
from docx.shared import Pt

from evals.preservation import preservation
from evals.tasks import DocxExpect, Task


def _heading_task(root: Path, level: int | None, *, existing: bool = False) -> Task:
    source = root / "input.docx"
    document = Document()
    title = document.add_paragraph("Draft plan", style="Heading 2" if existing else None)
    if level == 2:
        title.paragraph_format.space_after = Pt(8)
    document.add_paragraph("Keep this line.")
    document.save(source)
    headings = [{"text": "Release plan", "level": level}] if level else []
    return Task(
        name="heading-promotion",
        directory=root,
        brief="Edit the first paragraph.",
        inputs=[source],
        kind="docx",
        edit_checks=("facts", "headings") if level else ("facts",),
        expect=DocxExpect(
            facts=[["Release plan"]],
            original=source.name,
            may_change=["Draft plan"],
            headings=headings,
        ),
    )


@pytest.mark.parametrize("level", [1, 2])
def test_requested_heading_keeps_all_other_paragraph_properties(tmp_path: Path, level: int) -> None:
    task = _heading_task(tmp_path, level)
    result = tmp_path / "output.docx"
    document = Document(task.inputs[0])
    title, body = document.paragraphs
    title.text = "Release plan"
    title.style = f"Heading {level}"
    document.save(result)
    assert preservation(task, result)["preservation"]["changed"] == {}

    body.style = f"Heading {level}"
    title.paragraph_format.space_after = Pt(16)
    document.save(result)
    assert preservation(task, result)["preservation"]["changed"] == {
        "paragraph properties 1": 1,
        "paragraph properties 2": 1,
    }


@pytest.mark.parametrize("level,existing", [(None, False), (2, False), (2, True)])
def test_undeclared_or_wrong_heading_style_is_protected(
    tmp_path: Path, level: int | None, existing: bool
) -> None:
    task = _heading_task(tmp_path, level, existing=existing)
    result = tmp_path / "output.docx"
    document = Document(task.inputs[0])
    document.paragraphs[0].text = "Release plan"
    document.paragraphs[0].style = "Heading 1"
    document.save(result)
    assert preservation(task, result)["preservation"]["changed"] == {"paragraph properties 1": 1}
