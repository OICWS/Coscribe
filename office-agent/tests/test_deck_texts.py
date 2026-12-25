"""What the change list of a deck says of each text, so that no script has to read it again."""

import re
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from coscribe_pptx.build import check_file
from openpyxl import Workbook, load_workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import PROG_ID
from pptx.enum.text import MSO_AUTO_SIZE, MSO_UNDERLINE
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


def _others(before: bytes, edit: Callable[[Any], None]) -> str:
    return " | ".join(_edited(before, edit).get("other_changes", []))


def test_a_slide_size_that_changes_with_the_first_notes_is_named() -> None:
    def edit(deck: Any) -> None:
        deck.slides[0].notes_slide.notes_text_frame.text = "Pause here."
        deck.slide_width = Inches(13.333)

    assert "ppt/presentation.xml" in _others(_deck(), edit)


def _runs(deck: Any) -> list[Any]:
    return [p.runs[0] for p in deck.slides[0].placeholders[1].text_frame.paragraphs]


def test_another_paragraphs_format_is_named_beside_reworded_ones() -> None:
    deck = Presentation(BytesIO(_deck()))
    for run in _runs(deck):
        run.font.underline = True

    def edit(deck: Any) -> None:
        runs = _runs(deck)
        runs[0].text = "Plan the test"
        runs[1].font.underline = MSO_UNDERLINE.DOUBLE_LINE
        # Another paragraph still has a mark like it, so the text as a whole lost none.
        runs[2]._r.get_or_add_rPr().set("spc", "300")

    said = _edited(_saved(deck), edit)
    assert "underline dbl" in str(said["changes"])
    assert "paragraph 3: text format: new spc=300" in str(said["other_changes"])


def test_format_moved_to_other_words_of_the_same_text_is_named() -> None:
    deck = Presentation(BytesIO(_deck()))
    _runs(deck)[0]._r.get_or_add_rPr().set("spc", "300")

    def edit(deck: Any) -> None:
        runs = _runs(deck)
        del runs[0]._r.rPr.attrib["spc"]
        runs[1]._r.get_or_add_rPr().set("spc", "300")
        runs[2].text = "Report in May"

    others = _others(_saved(deck), edit)
    assert "paragraph 1: text format: lost spc=300" in others
    assert "paragraph 2: text format: new spc=300" in others


def test_a_cells_margin_is_named_beside_another_cells_fill() -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_table(2, 2, 0, 0, Inches(6), Inches(1))

    def edit(deck: Any) -> None:
        table = deck.slides[0].shapes[0].table
        table.cell(0, 0).fill.solid()
        table.cell(0, 0).fill.fore_color.rgb = RGBColor(0xDC, 0xDE, 0x64)
        table.cell(1, 1).margin_top = Inches(0.6)

    others = _others(_saved(deck), edit)
    assert "row 1, columns 1" in others and "row 2, columns 2: new marT=548640" in others


def test_a_shapes_own_settings_and_place_are_named_beside_its_new_words() -> None:
    def edit(deck: Any) -> None:
        slide = deck.slides[0]
        title = slide.shapes.title
        title.text_frame.paragraphs[0].runs[0].text = "New"
        title.rotation = 5
        slide.shapes._spTree.append(title._element)

    others = _others(_deck(), edit)
    assert 'settings of "Title 1"' in others and "drawn over which" in others


def test_notes_that_moved_are_named_beside_their_new_words() -> None:
    deck = Presentation(BytesIO(_deck()))
    deck.slides[0].notes_slide.notes_text_frame.text = "Pause."

    def edit(deck: Any) -> None:
        notes = deck.slides[0].notes_slide
        notes.notes_text_frame.text = "Pause here."
        notes.notes_placeholder.left = Inches(2)

    assert "notes of slide 1: objects or settings" in _others(_saved(deck), edit)


def test_a_chart_title_is_listed_though_a_text_box_says_the_same() -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for text in ("North", "South"):
        slide.shapes.add_textbox(0, 0, Inches(2), Inches(1)).text_frame.text = text
    data = CategoryChartData()
    data.categories = ["Q1", "Q2"]
    data.add_series("Sales", (1, 2))
    size = Inches(4), Inches(3)
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, *size, data).chart
    chart.has_title = True
    chart.chart_title.text_frame.text = "North"

    def edit(deck: Any) -> None:
        deck.slides[0].shapes[2].chart.chart_title.text_frame.paragraphs[0].runs[0].text = "South"

    (entry,) = _edited(_saved(deck), edit)["changes"]
    assert (entry["before"], entry["after"]) == ("North", "South")


def test_space_after_a_paragraph_counts_toward_the_height() -> None:
    deck = Presentation(BytesIO(_box(4, 2)))
    frame = deck.slides[0].shapes[0].text_frame
    frame.add_paragraph().text = "Second"

    def edit(deck: Any) -> None:
        paragraphs = deck.slides[0].shapes[0].text_frame.paragraphs
        paragraphs[0].space_after = Pt(300)
        paragraphs[1].runs[0].text = "Other"

    said = _edited(_saved(deck), edit)["changes"]
    assert any(str(entry.get("fits")).startswith("no") for entry in said)


def test_a_paragraphs_own_default_format_is_what_its_words_show() -> None:
    deck = Presentation(BytesIO(_deck()))
    paragraph = deck.slides[0].placeholders[1].text_frame.paragraphs[0]
    font = paragraph.font
    font.size, font.name, font.bold = Pt(47), "Georgia", True

    def edit(deck: Any) -> None:
        _runs(deck)[0].text = "Plan the test"

    (entry,) = _edited(_saved(deck), edit)["changes"]
    assert "47 pt Georgia bold" in entry["format"]


def test_a_copy_of_an_edited_copy_is_held_against_the_first_file(tmp_path: Path) -> None:
    first, second, third = (tmp_path / f"{n}.pptx" for n in ("a", "b", "c"))
    first.write_bytes(_deck())
    second.write_bytes(first.read_bytes())
    with checks_for_turn():
        _write(second, _retitle(0))
        third.write_bytes(second.read_bytes())
        entry = _write(third, _retitle(1))
    assert [c["was"] for c in entry["changes"]] == ["Plan", "Risks"]
    assert entry["compared_with"].startswith("a.pptx")


def test_the_last_paragraphs_can_go_while_another_is_reworded() -> None:
    def edit(deck: Any) -> None:
        paragraphs = deck.slides[0].placeholders[1].text_frame.paragraphs
        paragraphs[0].runs[0].text = "Plan the test"
        for paragraph in paragraphs[1:]:
            paragraph._p.getparent().remove(paragraph._p)

    said = _edited(_deck(), edit)
    assert [c.get("removed") for c in said["changes"]] == [None, *POINTS[1:]]
    assert "everything_else" in said and "other_changes" not in said


@pytest.mark.parametrize(
    ("marked", "named"),
    [("today", '"due", "today"'), ("due", ""), ("Total", '"Total", "due"')],
)
def test_a_mark_that_moves_to_another_word_of_a_reworded_text_is_named(
    marked: str, named: str
) -> None:
    def write(deck: Any, first: str, raised: str) -> None:
        paragraph = deck.slides[0].placeholders[1].text_frame.paragraphs[0]
        paragraph.clear()
        for word in (first, " due", " today"):
            run = paragraph.add_run()
            run.text = word
            if word.strip() == raised:
                run._r.get_or_add_rPr().set("baseline", "30000")

    deck = Presentation(BytesIO(_deck()))
    write(deck, "Amount", "due")
    others = _others(_saved(deck), lambda d: write(d, "Total", marked))
    assert others.partition("than before: ")[2].rstrip("'] ") == named


def test_a_change_late_in_a_long_text_is_shown_or_said_to_be_missing() -> None:
    start = "word " * 70

    def tail(*said: str) -> Callable[[Any], None]:
        def edit(deck: Any) -> None:
            _runs(deck)[0].text = said[0] + start + said[1]

        return edit

    deck = Presentation(BytesIO(_deck()))
    tail("A ", "USD100")(deck)
    said = _edited(_saved(deck), tail("A ", "USD900"))
    (entry,) = said["changes"]
    assert "USD100" in entry["was"] and "USD900" in entry["now"]
    assert "not_shown" not in entry and "everything_else" in said
    said = _edited(_saved(deck), tail("B ", "USD900"))
    assert "not_shown" in said["changes"][0] and "everything_else" not in said


def test_a_changed_embedded_file_is_said_to_be_unread() -> None:
    def book(value: int) -> BytesIO:
        workbook = Workbook()
        workbook.active["A1"] = value
        out = BytesIO()
        workbook.save(out)
        return BytesIO(out.getvalue())

    deck = Presentation(BytesIO(_deck()))
    size = Inches(1), Inches(1)
    deck.slides[0].shapes.add_ole_object(book(123), PROG_ID.XLSX, *size)

    def change(deck: Any) -> None:
        links = deck.slides[0].part.rels.values()
        part = next(link.target_part for link in links if link.reltype.endswith("/package"))
        part._blob = book(456).getvalue()

    said = _edited(_saved(deck), change)
    assert "embedded object" in str(said["not_compared"]) and "everything_else" not in said
    assert "package of slide 1" in said["other_changes"]
    # One that is byte for byte the same is no gap in the comparison.
    assert "everything_else" in _edited(_saved(deck), _retitle(0))


@pytest.mark.parametrize(
    ("old", "new", "named"),
    [
        # Within a word that stays, and within one that is replaced.
        ("12 m[3]", "18 [m]3", "m3"),
        ("12 m[3]", "18 [k]m3", "km3"),
        ("12 m[3]", "18 k[m3]", "km3"),
        ("a[1]b then", "ab[2] then", "ab2"),
        # From one replaced word to another, as many or not.
        ("[alpha] beta", "gamma [delta]", "gamma"),
        ("[alpha] beta", "gamma new [delta]", "gamma"),
        # Kept where they were.
        ("12 m[3]", "18 m[3]", ""),
        ("12 m[3]", "12 km[3]", ""),
        ("the 1[st] day", "the 22[nd] day", ""),
        ("[alpha] beta", "[gamma] delta", ""),
        ("[alpha] beta", "[alpha] new beta", ""),
    ],
)
def test_a_mark_is_followed_to_the_letter(old: str, new: str, named: str) -> None:
    def write(deck: Any, text: str) -> None:
        paragraph = deck.slides[0].placeholders[1].text_frame.paragraphs[0]
        paragraph.clear()
        # What stands in brackets is raised.
        for n, piece in enumerate(re.split(r"[\[\]]", text)):
            if piece:
                run = paragraph.add_run()
                run.text = piece
                if n % 2:
                    run._r.get_or_add_rPr().set("baseline", "30000")

    deck = Presentation(BytesIO(_deck()))
    write(deck, old)
    others = _others(_saved(deck), lambda d: write(d, new))
    assert (f'"{named}"' in others) if named else not others


@pytest.mark.parametrize("cached", [True, False])
def test_a_changed_workbook_behind_the_same_chart_is_said_to_be_unread(cached: bool) -> None:
    data = CategoryChartData()
    data.categories = ["East", "West"]
    data.add_series("Units", (17, 20))
    deck = Presentation(BytesIO(_deck()))
    size = Inches(1), Inches(1), Inches(4), Inches(3)
    chart = deck.slides[0].shapes.add_chart(XL_CHART_TYPE.PIE, *size, data).chart
    if not cached:
        for node in list(chart._chartSpace.iter("{*}numCache")):
            node.getparent().remove(node)

    def edit(deck: Any) -> None:
        shape = next(s for s in deck.slides[0].shapes if s.has_chart)
        part = shape.chart.part.chart_workbook.xlsx_part
        book = load_workbook(BytesIO(part.blob))
        book.active["B2"] = 99
        out = BytesIO()
        book.save(out)
        part._blob = out.getvalue()

    said = _edited(_saved(deck), edit)
    assert "workbook behind a chart" in str(said["not_compared"]) and "everything_else" not in said
    assert ("unsupported chart data" in str(said["not_compared"])) != cached

    # A chart that differs too, here by its title, doesn't show what its workbook says.
    def rename_too(deck: Any) -> None:
        edit(deck)
        chart = next(s.chart for s in deck.slides[0].shapes if s.has_chart)
        chart.chart_title.text_frame.text = "Stock update"

    said = _edited(_saved(deck), rename_too)
    assert "workbook behind a chart" in str(said["not_compared"]) and "everything_else" not in said


def test_a_new_chart_has_no_earlier_workbook_to_compare() -> None:
    def edit(deck: Any) -> None:
        data = CategoryChartData()
        data.categories = ["East", "West"]
        data.add_series("Units", (17, 20))
        size = Inches(1), Inches(1), Inches(4), Inches(3)
        deck.slides[0].shapes.add_chart(XL_CHART_TYPE.PIE, *size, data)

    assert "not_compared" not in _edited(_deck(), edit)
