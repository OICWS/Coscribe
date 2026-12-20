"""Small offline regressions for the scorer. No manifest downloads."""

from pathlib import Path

import pytest
from openpyxl import Workbook
from pptx import Presentation

from evals import xlsx_checks
from evals.preservation import preservation
from evals.tasks import Expect, Task, XlsxExpect


def test_title_replacement_keeps_layout_geometry(tmp_path: Path) -> None:
    source, answer = tmp_path / "input.pptx", tmp_path / "answer.pptx"
    deck = Presentation()
    title = deck.slides.add_slide(deck.slide_layouts[0]).shapes.title
    title.text = "Previous title"
    deck.save(source)
    task = Task(
        "title",
        tmp_path,
        "Change the title.",
        [source],
        Expect(
            [["New title"]],
            1,
            1,
            original=source.name,
            may_change=["Previous title"],
            absent=["Previous title"],
        ),
        edit_checks=("facts", "pages"),
    )
    title.text = "New title"
    deck.save(answer)
    assert preservation(task, answer)["preservation"]["changed"] == {}
    title.left += 914400
    deck.save(answer)
    changed = preservation(task, answer)["preservation"]["changed"]
    assert f"left slide 1 shape {title.shape_id}" in changed


def test_only_unchanged_protected_calculation_errors_belong_to_the_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(xlsx_checks, "render_pages", lambda *args: {})
    source, answer = tmp_path / "input.xlsx", tmp_path / "answer.xlsx"
    book = Workbook()
    sheet = book.active
    sheet["A1"] = 1
    sheet["B2"] = "=1/0"  # No saved cache, but recalculating the input proves the error.
    book.save(source)
    task = Task(
        "date",
        tmp_path,
        "Change A1.",
        [source],
        XlsxExpect([], original=source.name, may_change=["Sheet!A1"]),
        kind="xlsx",
        edit_checks=("cells", "recalc"),
    )
    original = source.read_bytes()

    def score() -> dict:
        book.save(answer)
        delivered = answer.read_bytes()
        result = xlsx_checks.check_workbook(task, answer, tmp_path, tmp_path / "render")
        assert (original, delivered) == (source.read_bytes(), answer.read_bytes())
        return result["recalc"]

    sheet["A1"] = 2
    clean = score()
    assert clean["ok"] and clean["input_errors"] == {"Sheet!B2": "#DIV/0!"}
    sheet["B2"] = "=2/0"
    assert not score()["ok"]
    sheet["B2"] = "=1/0"
    sheet["A1"] = "=1/0"
    assert score()["error_locations"] == {"#DIV/0!": ["Sheet!A1"]}
    book.save(source)
    original = source.read_bytes()
    assert not score()["ok"]  # An error on the target itself is never protected.
