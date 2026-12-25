"""What the change list of a deck says of each text, so that no script has to read it again."""

from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from coscribe_pptx.build import check_file
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches, Pt

from coscribe.tools._revisions import checks_for_turn
from coscribe.tools._what_changed import after_a_tool, what_changed

POINTS = ["Plan the pilot", "Ask three teams", "Report in June"]


def _saved(deck: Any) -> bytes:
    out = BytesIO()
    deck.save(out)
    return out.getvalue()


def _deck() -> bytes:
    deck = Presentation()
    for title in ("Plan", "Risks"):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = "\n".join(POINTS)
    return _saved(deck)


def _edited(before: bytes, edit: Callable[[Any], None]) -> dict[str, Any]:
    deck = Presentation(BytesIO(before))
    edit(deck)
    return what_changed("deck", before, _saved(deck))


def _insert(slide: Any, at: int, text: str) -> Any:
    frame = slide.placeholders[1].text_frame
    new = frame.add_paragraph()
    new.text = text
    frame.paragraphs[at]._p.addprevious(new._p)
    return new


def test_a_new_paragraph_is_compared_with_the_one_beside_it() -> None:
    said = _edited(_deck(), lambda deck: _insert(deck.slides[0], 1, "Pick a date"))
    (entry,) = said["changes"]
    assert (entry["slide"], entry["paragraph"], entry["new"]) == (1, 2, "Pick a date")
    # The size and the bullet stand in the master only.
    assert entry["format"].startswith("32 pt Calibri not bold") and "bullet •" in entry["format"]
    assert entry["beside"] == "same format as paragraph 3 after it"
    assert "2 slides" in said["everything_else"] and "other_changes" not in said


def test_a_new_paragraph_unlike_its_neighbours_says_in_what() -> None:
    def edit(deck: Any) -> None:
        run = _insert(deck.slides[0], 1, "Pick a date").runs[0]
        run.font.bold, run.font.size = True, Pt(20)

    beside = _edited(_deck(), edit)["changes"][0]["beside"]
    assert beside.startswith("unlike paragraph 3") and "32 pt Calibri not bold" in beside
    assert "bullet" not in beside


def test_a_format_that_nobody_asked_for_is_shown_beside_the_new_words() -> None:
    def edit(deck: Any) -> None:
        paragraph = deck.slides[1].placeholders[1].text_frame.paragraphs[2]
        paragraph.runs[0].text = "Report in July"
        paragraph.runs[0].font.color.rgb = RGBColor(192, 0, 0)

    (entry,) = _edited(_deck(), edit)["changes"]
    assert (entry["was"], entry["now"]) == ("Report in June", "Report in July")
    assert "C00000" in entry["format"] and "C00000" not in entry["format_was"]


def test_words_in_another_look_than_the_rest_are_named() -> None:
    def edit(deck: Any) -> None:
        run = deck.slides[0].placeholders[1].text_frame.paragraphs[0].add_run()
        run.text, run.font.bold = " now", True

    (entry,) = _edited(_deck(), edit)["changes"]
    assert '"now" in 32 pt Calibri bold' in entry["format"]


def _box(width: float, height: float) -> bytes:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(width), Inches(height))
    box.text_frame.word_wrap, box.text_frame.auto_size = True, MSO_AUTO_SIZE.NONE
    box.text_frame.text = "Short title"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(24)
    return _saved(deck)


def _lengthen(deck: Any) -> None:
    runs = deck.slides[0].shapes[0].text_frame.paragraphs[0].runs
    runs[0].text = "A title that is longer than the box it was written for is wide"


def test_a_text_that_wraps_more_or_leaves_its_box_is_said_so() -> None:
    (narrow,) = _edited(_box(4, 0.6), _lengthen)["changes"]
    assert narrow["lines"].endswith("was 1") and narrow["fits"].startswith("no")
    (tall,) = _edited(_box(4, 3), _lengthen)["changes"]
    assert tall["lines"] == narrow["lines"] and "fits" not in tall
    (wide,) = _edited(_box(12, 0.6), _lengthen)["changes"]
    assert wide["lines"] == "1, as before" and "fits" not in wide


def test_a_text_in_a_table_and_its_fill_are_named_by_cell() -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(2, 2, 0, 0, Inches(6), Inches(1)).table
    table.cell(1, 0).text = "Cost"

    def edit(deck: Any) -> None:
        table = deck.slides[0].shapes[0].table
        table.cell(1, 0).text_frame.paragraphs[0].runs[0].text = "Price"
        table.cell(0, 1).fill.solid()
        table.cell(0, 1).fill.fore_color.rgb = RGBColor(255, 255, 0)

    said = _edited(_saved(deck), edit)
    (entry,) = said["changes"]
    assert entry["in"].endswith("row 2, column 1") and entry["now"] == "Price"
    assert entry["format"] == "as before: 18 pt Calibri not bold colour tx1"
    (fill,) = said["other_changes"]
    assert "row 1, columns 2" in fill and "FFFF00" in fill


def test_the_words_of_an_added_and_a_removed_object_are_listed() -> None:
    def edit(deck: Any) -> None:
        slide = deck.slides[0]
        slide.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text_frame.text = "Draft"
        title = slide.shapes.title._element
        title.getparent().remove(title)

    said = _edited(_deck(), edit)
    assert {(c.get("new"), c.get("removed")) for c in said["changes"]} == {
        ("Draft", None),
        (None, "Plan"),
    }


def test_the_first_notes_are_listed_without_the_parts_they_bring() -> None:
    def edit(deck: Any) -> None:
        deck.slides[1].notes_slide.notes_text_frame.text = "Pause here."

    said = _edited(_deck(), edit)
    assert "Pause here." in str(said["changes"])
    assert not [line for line in said["other_changes"] if ".xml" in line]


def _write(path: Path, edit: Callable[[Any], None]) -> dict[str, Any]:
    before = path.read_bytes()
    deck = Presentation(BytesIO(before))
    edit(deck)
    path.write_bytes(_saved(deck))
    entry: dict[str, Any] = after_a_tool({}, path.name, before, path, path)["what_changed"][0]
    return entry


def _retitle(number: int) -> Callable[[Any], None]:
    def edit(deck: Any) -> None:
        deck.slides[number].shapes.title.text_frame.paragraphs[0].runs[0].text = "New"

    return edit


def test_a_copy_is_held_against_its_source_through_every_edit(tmp_path: Path) -> None:
    source, copy = tmp_path / "input.pptx", tmp_path / "output.pptx"
    source.write_bytes(_deck())
    copy.write_bytes(source.read_bytes())
    with checks_for_turn():
        _write(copy, _retitle(0))
        entry = _write(copy, _retitle(1))
        assert [c["was"] for c in entry["changes"]] == ["Plan", "Risks"]
        assert entry["compared_with"].startswith("input.pptx")
        assert entry["source_file"] == "input.pptx has not changed"
        source.write_bytes(_box(4, 1))
        said = after_a_tool({}, copy.name, _deck(), copy, copy)
        entry = said["what_changed"][0]
        assert entry["compared_with"] == "the version before" and "source_file" not in entry


@pytest.mark.parametrize("scale", [1, 2])
def test_a_group_drawn_at_another_scale_has_no_line_count(scale: int) -> None:
    deck = Presentation()
    group = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_group_shape()
    box = group.shapes.add_textbox(0, 0, Inches(4), Inches(1))
    box.text_frame.word_wrap = True
    box.text_frame.text = "One"
    group.width = group.width * scale

    def edit(deck: Any) -> None:
        deck.slides[0].shapes[0].shapes[0].text_frame.paragraphs[0].runs[0].text = "Two"

    (entry,) = _edited(_saved(deck), edit)["changes"]
    assert ("lines" in entry) == (scale == 1)


def test_the_closing_check_offers_no_smaller_size(tmp_path: Path) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    off = slide.shapes.add_textbox(Inches(9), Inches(1), Inches(4), Inches(0.5))
    off.text_frame.text = "Off the right edge of the page"
    low = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(3), Inches(0.4))
    low.text_frame.word_wrap = True
    low.text_frame.text = "Far more words than such a small box can hold. " * 6
    low.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
    low.fill.solid()
    low.fill.fore_color.rgb = RGBColor(0xEE, 0xEE, 0xEE)
    path = tmp_path / "d.pptx"
    deck.save(str(path))
    said = str(check_file(path).pages[0])
    assert "edge of the page" in said and "lines past the" in said
    assert "smaller" not in said
