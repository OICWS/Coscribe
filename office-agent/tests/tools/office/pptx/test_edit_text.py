import json
from pathlib import Path
from typing import Any

import pytest

from .helpers import (
    _tools_by_name,
)


def test_edit_pptx_text_changes_title_and_content_leaving_the_rest_untouched(
    tmp_path: Path,
) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path / "workspace")
    tools["WritePresentation"](
        path="deck.pptx",
        content="# Slide One\n- original a\n- original b\n\n---\n\n# Slide Two\n- untouched",
    )

    result = tools["EditSlideText"](
        path="deck.pptx", slide=1, title="New Title", content="- new bullet"
    )
    assert result["written"] == {"title": "New Title", "content": "new bullet"}

    prs = Presentation(str(tmp_path / "workspace" / "deck.pptx"))
    slide1 = prs.slides[0]
    assert slide1.shapes.title.text == "New Title"
    body = next(
        p
        for p in slide1.placeholders
        if p.placeholder_format.idx != slide1.shapes.title.placeholder_format.idx
    )
    assert [p.text for p in body.text_frame.paragraphs] == ["new bullet"]
    # Slide 2 (not addressed by this call) is exactly as WritePresentation left it.
    slide2 = prs.slides[1]
    assert slide2.shapes.title.text == "Slide Two"


def test_edit_pptx_text_title_only_leaves_existing_content_placeholder_alone(
    tmp_path: Path,
) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path / "workspace")
    tools["WritePresentation"](path="deck.pptx", content="# Old Title\n- keep me")

    tools["EditSlideText"](path="deck.pptx", slide=1, title="Renamed")

    prs = Presentation(str(tmp_path / "workspace" / "deck.pptx"))
    slide = prs.slides[0]
    assert slide.shapes.title.text == "Renamed"
    body = next(
        p
        for p in slide.placeholders
        if p.placeholder_format.idx != slide.shapes.title.placeholder_format.idx
    )
    assert body.text_frame.text == "keep me"


def test_edit_pptx_text_content_only_leaves_existing_title_alone(tmp_path: Path) -> None:
    from pptx import Presentation

    tools = _tools_by_name(tmp_path / "workspace")
    tools["WritePresentation"](path="deck.pptx", content="# Keep Me\n- old bullet")

    tools["EditSlideText"](path="deck.pptx", slide=1, content="- replaced bullet")

    prs = Presentation(str(tmp_path / "workspace" / "deck.pptx"))
    slide = prs.slides[0]
    assert slide.shapes.title.text == "Keep Me"
    body = next(
        p
        for p in slide.placeholders
        if p.placeholder_format.idx != slide.shapes.title.placeholder_format.idx
    )
    assert body.text_frame.text == "replaced bullet"


def test_edit_pptx_text_neither_title_nor_content_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path / "workspace")
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- x")

    with pytest.raises(ValueError, match="needs title and/or content, or find"):
        tools["EditSlideText"](path="deck.pptx", slide=1)


def test_edit_pptx_text_title_on_slide_with_no_title_placeholder_raises(
    tmp_path: Path,
) -> None:
    tools = _tools_by_name(tmp_path / "workspace")
    # A table-only slide chunk still gets a title placeholder from
    # _TITLE_ONLY_LAYOUT in this codebase's WritePresentation, so build a slide
    # with none the same way _make_fake_template's "Blank" layout does.
    from pptx import Presentation

    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[6])  # "Blank" -- no placeholders at all
    (tmp_path / "workspace").mkdir(parents=True, exist_ok=True)
    prs.save(str(tmp_path / "workspace" / "blank.pptx"))

    with pytest.raises(ValueError, match="no title placeholder"):
        tools["EditSlideText"](path="blank.pptx", slide=1, title="New Title")


def test_edit_pptx_text_rejects_a_table_in_content(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path / "workspace")
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- x")

    with pytest.raises(ValueError, match="doesn't support tables"):
        tools["EditSlideText"](
            path="deck.pptx", slide=1, content="| a | b |\n| --- | --- |\n| 1 | 2 |"
        )


def test_edit_pptx_text_out_of_range_placeholder_index_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path / "workspace")
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- x")

    with pytest.raises(ValueError, match="placeholder_index=1"):
        tools["EditSlideText"](path="deck.pptx", slide=1, content="- y", placeholder_index=1)


def test_edit_pptx_text_placeholder_index_reaches_the_second_content_placeholder(
    tmp_path: Path,
) -> None:
    """Regression coverage for the real gap FillTemplate still has
    (see its own tests/docstring): a "two column" slide has two
    independent content placeholders, and placeholder_index lets
    EditSlideText address the second one specifically -- verified live
    against a real Microsoft-authored template's identical layout shape."""
    from pptx import Presentation

    tools = _tools_by_name(tmp_path / "workspace")
    tools["WritePresentation"](
        path="deck.pptx",
        content="layout: two-column\n# Two Columns\n- left one\n\n>>>\n\n- right one",
    )

    tools["EditSlideText"](
        path="deck.pptx", slide=1, content="- left replaced", placeholder_index=0
    )
    tools["EditSlideText"](
        path="deck.pptx", slide=1, content="- right replaced", placeholder_index=1
    )

    prs = Presentation(str(tmp_path / "workspace" / "deck.pptx"))
    slide = prs.slides[0]
    bodies = [
        p
        for p in slide.placeholders
        if p.placeholder_format.idx != slide.shapes.title.placeholder_format.idx
    ]
    assert [p.text_frame.text for p in bodies] == ["left replaced", "right replaced"]


def test_edit_pptx_text_is_write_local_and_requires_approval(tmp_path: Path) -> None:
    from coscribe.runtime import get_tool_metadata

    tools = _tools_by_name(tmp_path / "workspace")
    metadata = get_tool_metadata(tools["EditSlideText"])  # type: ignore[arg-type]
    assert metadata.risk_category == "WRITE_LOCAL"
    assert metadata.requires_approval is True


def test_slide_text_echo_limits_long_values_and_omits_untouched_fields(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    tools["WritePresentation"](path="deck.pptx", content="# Title\n- body")
    result = tools["EditSlideText"](path="deck.pptx", slide=1, content="- " + "x" * 200)
    assert result["written"] == {"content": "x" * 159 + "…"}


# --- What a change of words keeps ---

_LINK = '<a:hlinkClick r:id="{rid}" tooltip="Opens the price list"/>'
_RICH = (
    '<a:p><a:pPr algn="ctr"/>'
    '<a:r><a:rPr lang="en-US" sz="2600"/><a:t>Margin </a:t></a:r>'
    '<a:r><a:rPr lang="en-US" sz="3100" b="1"><a:solidFill><a:srgbClr val="FF0000"/></a:solidFill>'
    "</a:rPr><a:t>12%</a:t></a:r>"
    '<a:r><a:rPr lang="en-US"/><a:t>, see </a:t></a:r>'
    '<a:r><a:rPr lang="en-US">{link}</a:rPr><a:t>prices</a:t></a:r>'
    '<a:r><a:rPr lang="en-US"/><a:t> for page </a:t></a:r>'
    '<a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="en-US"/>'
    "<a:t>1</a:t></a:fld>"
    '<a:endParaRPr lang="en-US"/></a:p>'
)
_SAYS = "Margin 12%, see prices for page 1"
_NS = (
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)
_WRITERS = ("title", "content", "cell", "cells", "notes")


def _rich_deck(folder: Path) -> Path:
    """The same mixed paragraph in a title, a body, a table cell and the notes."""
    from lxml import etree
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.add_table(1, 2, 0, 0, 3_000_000, 500_000).table.cell(0, 1).text = "Neighbor"
    for body, part in _bodies(slide):
        rid = part.relate_to("https://example.com/prices", RT.HYPERLINK, is_external=True)
        xml = _RICH.format(link=_LINK.format(rid=rid)).replace("<a:p>", f"<a:p {_NS}>", 1)
        for paragraph in body.findall("{*}p"):
            body.remove(paragraph)
        body.append(etree.fromstring(xml))
    path = folder / "deck.pptx"
    prs.save(path)
    return path


def _bodies(slide: Any) -> list[tuple[Any, Any]]:
    table = next(s for s in slide.shapes if s.has_table).table
    return [
        (slide.shapes.title.text_frame._txBody, slide.part),
        (slide.placeholders[1].text_frame._txBody, slide.part),
        (table.cell(0, 0).text_frame._txBody, slide.part),
        (slide.notes_slide.notes_text_frame._txBody, slide.notes_slide.part),
    ]


def _body_xml(path: Path, writer: str) -> str:
    from lxml import etree
    from pptx import Presentation

    where = {"title": 0, "content": 1, "cell": 2, "cells": 2, "notes": 3}[writer]
    return etree.tostring(_bodies(Presentation(path).slides[0])[where][0]).decode()


def _write(path: Path, writer: str, text: str) -> dict[str, Any]:
    tools: Any = _tools_by_name(path.parent)
    if writer == "notes":
        return tools["SetSpeakerNotes"](path=path.name, slide=1, notes=text)
    if writer == "cell":
        at = dict(slide=1, shape_index=2, row=0, col=0)
        return tools["EditTableCell"](path=path.name, **at, text=text)
    if writer == "cells":
        edits = json.dumps([dict(row=0, col=0, text=text)])
        return tools["EditTableCells"](path=path.name, slide=1, shape_index=2, edits=edits)
    if writer == "content" and text.strip():
        text = f"- {text}"
    return tools["EditSlideText"](path=path.name, slide=1, **{writer: text})


@pytest.mark.parametrize("writer", _WRITERS)
def test_writing_back_the_same_words_changes_nothing(tmp_path: Path, writer: str) -> None:
    path = _rich_deck(tmp_path)
    before = _body_xml(path, writer)

    receipt = _write(path, writer, _SAYS)["receipt"]

    assert _body_xml(path, writer) == before
    assert receipt["requested"] == [] and receipt["collateral"] == []


@pytest.mark.parametrize("writer", _WRITERS)
@pytest.mark.parametrize(
    "new,old_part,new_part",
    [
        ("Margin 18%, see prices for page 1", ">12%<", ">18%<"),
        ("Profit 12%, see prices for page 1", ">Margin <", ">Profit <"),
        ("Margin 12%, see costs for page 1", ">prices<", ">costs<"),
        ("Margin 12%, see prices on page 1", "> for page <", "> on page <"),
        (
            "Profit 12%, see prices on page 1",
            (">Margin <", "> for page <"),
            (">Profit <", "> on page <"),
        ),
        (
            "Margin 12%, see prices for page 1.",
            "</a:fld>",
            "</a:fld><a:r><a:rPr/><a:t>.</a:t></a:r>",
        ),
    ],
)
def test_changed_words_look_like_the_ones_they_replace(
    tmp_path: Path, writer: str, new: str, old_part: Any, new_part: Any
) -> None:
    path = _rich_deck(tmp_path)
    before = _body_xml(path, writer)

    receipt = _write(path, writer, new)["receipt"]

    after = _body_xml(path, writer).replace(
        '<a:r><a:rPr lang="en-US"/><a:t>.<', "<a:r><a:rPr/><a:t>.<"
    )
    if isinstance(old_part, str):
        old_part, new_part = (old_part,), (new_part,)
    for old, words in zip(old_part, new_part, strict=True):
        before = before.replace(old, words)
    assert after == before
    assert receipt["collateral"] == []


@pytest.mark.parametrize("writer", _WRITERS)
@pytest.mark.parametrize(
    "new,why",
    [
        ("Margin 12%, look at costs for page 1", "link"),
        ("Margin 12%, see prices for page 7", "number"),
    ],
)
def test_words_that_would_lose_a_link_or_a_field_are_refused(
    tmp_path: Path, writer: str, new: str, why: str
) -> None:
    path = _rich_deck(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match=why):
        _write(path, writer, new)
    assert path.read_bytes() == before


@pytest.mark.parametrize("writer", _WRITERS)
@pytest.mark.parametrize("empty", ["", "  "])
def test_an_empty_text_clears_the_old_one(tmp_path: Path, writer: str, empty: str) -> None:
    path = _rich_deck(tmp_path)

    receipt = _write(path, writer, empty)["receipt"]

    left = _body_xml(path, writer)
    assert "Margin" not in left and "hlinkClick" not in left and "a:fld" not in left
    assert receipt["collateral"] == []
    # What is typed next still has the look of the text that was there.
    _write(path, writer, "Later")
    assert 'sz="2600"' in _body_xml(path, writer)


@pytest.mark.parametrize("writer", ("title", "content", "cell", "cells"))
def test_emphasis_is_added_where_asked_and_nothing_else_moves(tmp_path: Path, writer: str) -> None:
    path = _rich_deck(tmp_path)
    before = _body_xml(path, writer)

    _write(path, writer, _SAYS.replace("Margin", "*Margin*").replace("12%", "**12%**"))

    after = _body_xml(path, writer)
    assert '<a:rPr lang="en-US" sz="2600" i="1"/><a:t>Margin</a:t>' in after
    assert after.split("12%")[1] == before.split("12%")[1]


def test_an_added_line_looks_like_the_one_above_it(tmp_path: Path) -> None:
    path = _rich_deck(tmp_path)
    before = _body_xml(path, "cell")

    _write(path, "cell", _SAYS + "\nSecond line")

    after = _body_xml(path, "cell")
    first, second = after.split("</a:p><a:p>")
    assert first == before.split("</a:p>")[0].rstrip()
    assert 'algn="ctr"' in second and 'sz="2600"' in second and "hlinkClick" not in second


@pytest.mark.parametrize(
    "find,replace,changed",
    [
        ("Margin 12%", "Margin 12%", None),
        ("Margin 12%", "Margin 18%", (">12%<", ">18%<")),
        ("12%, see", "18%, see", (">12%<", ">18%<")),
        ("see prices", "see costs", (">prices<", ">costs<")),
        ("prices for", "prices on", ("> for page <", "> on page <")),
    ],
)
def test_find_and_replace_changes_only_the_words_that_differ(
    tmp_path: Path, find: str, replace: str, changed: tuple[str, str] | None
) -> None:
    path = _rich_deck(tmp_path)
    before = {w: _body_xml(path, w) for w in _WRITERS}
    tools: Any = _tools_by_name(tmp_path)

    receipt = tools["EditSlideText"](path="deck.pptx", slide=1, find=find, replace=replace)[
        "receipt"
    ]

    for writer in ("title", "content", "cell"):
        wanted = before[writer].replace(*changed) if changed else before[writer]
        assert _body_xml(path, writer) == wanted
    assert _body_xml(path, "notes") == before["notes"]
    assert receipt["collateral"] == [] and bool(receipt["requested"]) == bool(changed)


def test_find_and_replace_refuses_words_that_are_only_partly_linked(tmp_path: Path) -> None:
    path = _rich_deck(tmp_path)
    before = path.read_bytes()
    tools: Any = _tools_by_name(tmp_path)
    with pytest.raises(ValueError, match="link on only some"):
        tools["EditSlideText"](path="deck.pptx", slide=1, find="see prices", replace="our rates")
    assert path.read_bytes() == before


@pytest.mark.parametrize("writer", ("title", "content", "cell", "cells"))
def test_emphasis_that_ends_inside_a_date_keeps_the_date_whole(tmp_path: Path, writer: str) -> None:
    from pptx import Presentation

    path = _rich_deck(tmp_path)
    prs = Presentation(path)
    for body, _ in _bodies(prs.slides[0]):
        body.find(".//{*}fld/{*}t").text = "2026-12-23"
    prs.save(path)
    before = _body_xml(path, writer)

    _write(path, writer, "Margin 12%, see prices for **page 2026**-12-23")

    after = _body_xml(path, writer)
    assert after.count("2026-12-23") == after.count("-12-23") == 1
    assert after.split("<a:fld")[1] == before.split("<a:fld")[1]
    assert 'b="1"/><a:t>page </a:t>' in after


def test_a_line_that_only_loses_its_bullet_loses_it(tmp_path: Path) -> None:
    path = _rich_deck(tmp_path)
    tools: Any = _tools_by_name(tmp_path)
    for _ in range(2):
        receipt = tools["EditSlideText"](path="deck.pptx", slide=1, content=_SAYS)["receipt"]
        assert _body_xml(path, "content").count("<a:buNone/>") == 1
    assert receipt["requested"] == []
    # Read shows every line as a bullet, so its text written back asks for nothing.
    before = _body_xml(path, "content")
    _write(path, "content", _SAYS)
    assert _body_xml(path, "content") == before


_LIST = (
    ("Budget", 0, '<a:rPr lang="en-US" sz="2400"/>'),
    ("Staff first", 1, '<a:rPr lang="en-US" sz="1800" i="1"/>'),
    ("Rooms", 1, '<a:rPr lang="en-US" sz="1800" i="1"/>'),
    ("Dates", 0, '<a:rPr lang="en-US" sz="2400"/>'),
)


def _list_deck(folder: Path, slides: int = 1) -> Path:
    """Slides whose body is a list of two levels, each level with a look of its own."""
    from lxml import etree
    from pptx import Presentation

    prs = Presentation()
    for number in range(1, slides + 1):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Plan {number}"
        body = slide.placeholders[1].text_frame._txBody
        body.remove(body.find("{*}p"))
        for text, level, look in _LIST:
            props = f'<a:pPr lvl="{level}"/>' if level else ""
            run = f"<a:r>{look}<a:t>{text}</a:t></a:r>"
            body.append(etree.fromstring(f"<a:p {_NS}>{props}{run}</a:p>"))
    path = folder / "deck.pptx"
    prs.save(path)
    return path


def _lines(path: Path, slide: int = 1) -> list[tuple[str, int, float | None]]:
    """Text, level and size in points of each line of the slide's body."""
    from pptx import Presentation

    body = Presentation(path).slides[slide - 1].placeholders[1].text_frame
    return [
        (p.text, p.level, p.runs[0].font.size.pt if p.runs and p.runs[0].font.size else None)
        for p in body.paragraphs
    ]


def _edit(path: Path, *edits: dict[str, Any]) -> Any:
    tools: Any = _tools_by_name(path.parent)
    result = tools["EditSlideText"](path=path.name, edits=json.dumps(edits))
    assert result["receipt"]["collateral"] == []
    return result


_OLD = [("Budget", 0, 24), ("Staff first", 1, 18), ("Rooms", 1, 18), ("Dates", 0, 24)]


def test_one_call_changes_paragraphs_and_notes_on_several_slides(tmp_path: Path) -> None:
    from pptx import Presentation

    path = _list_deck(tmp_path, slides=4)

    result = _edit(
        path,
        {"slide": 1, "after": "Rooms", "text": "Two halls\nOne yard", "notes": "Say hello"},
        {"slide": 2, "before": "Budget", "text": "Goal"},
        {"slide": 2, "add_notes": "Later"},
        {"slide": 3, "paragraph": "Staff", "remove": True},
        {"slide": 3, "paragraph": "Dates", "text": "Days", "bold": True, "color": "#c00000"},
        {"slide": 1, "add_notes": "Ask twice"},
        {"slide": 1, "find_notes": "hello", "replace": "goodbye"},
    )

    assert _lines(path, 1) == [
        *_OLD[:3], ("Two halls", 1, 18), ("One yard", 1, 18), _OLD[3],
    ]  # fmt: skip
    assert _lines(path, 2) == [("Goal", 0, 24), *_OLD]
    assert _lines(path, 3) == [_OLD[0], _OLD[2], ("Days", 0, 24)]
    assert _lines(path, 4) == _OLD
    slides = Presentation(path).slides
    notes = [s.notes_slide.notes_text_frame.text for s in slides if s.has_notes_slide]
    assert notes == ["Say goodbye\nAsk twice", "Later"]
    fonts = [p.runs[0].font for p in slides[2].placeholders[1].text_frame.paragraphs]
    assert [f.bold for f in fonts] == [None, None, True]
    assert str(fonts[2].color.rgb) == "C00000"
    assert result["edits"][0]["written"]["notes"] == "Say hello"


@pytest.mark.parametrize("place", ("title", "content", "cell"))
def test_a_new_paragraph_takes_the_usual_look_and_no_link_of_its_neighbour(
    tmp_path: Path, place: str
) -> None:
    from pptx import Presentation

    path = _rich_deck(tmp_path)
    prs = Presentation(path)
    for number, (body, _) in enumerate(_bodies(prs.slides[0])):
        body.find(".//{*}r/{*}t").text = f"Margin of plan {number} "
    prs.save(path)
    before = _body_xml(path, place)
    number = ("title", "content", "cell").index(place)

    _edit(path, {"slide": 1, "after": f"plan {number}", "text": "**Next** step", "bold": False})

    old, new = _body_xml(path, place).split("</a:p><a:p")
    assert before.startswith(old)
    # The words "Margin of plan" are more than the red "12%" and the linked "prices".
    assert 'algn="ctr"' in new and new.count('sz="2600" b="0"') == 2
    assert "hlinkClick" not in new and "a:fld" not in new and "FF0000" not in new


def test_a_paragraph_that_is_not_named_clearly_is_refused(tmp_path: Path) -> None:
    from pptx import Presentation

    path = _list_deck(tmp_path)
    prs = Presentation(path)
    box = prs.slides[0].shapes.add_textbox(0, 0, 900_000, 900_000)
    box.name = "Aside"
    box.text_frame.text = "Rooms to rent"
    prs.slides[0].notes_slide.notes_text_frame.text = "Only here"
    prs.save(path)
    before = path.read_bytes()

    for phrase, why in (
        ("s", r"4 paragraphs on slide 1 have 's'.*'Rooms to rent' in 'Aside'"),
        ("Only here", "No paragraph on slide 1"),
        ("  ", "empty text names none"),
    ):
        with pytest.raises(ValueError, match=why):
            _edit(path, {"slide": 1, "paragraph": phrase, "bold": True})
    assert path.read_bytes() == before
    # All of its words name a paragraph, although another one has them too.
    _edit(path, {"slide": 1, "paragraph": "Rooms", "remove": True})
    assert [line[0] for line in _lines(path)] == ["Budget", "Staff first", "Dates"]


@pytest.mark.parametrize(
    "entry,why",
    [
        ({"after": "Rooms"}, "after needs text"),
        ({"after": "Rooms", "text": "x", "remove": True}, "no remove"),
        ({"paragraph": "Rooms"}, "paragraph needs remove, or else"),
        ({"paragraph": "Rooms", "bold": True, "remove": True}, "paragraph needs remove, or else"),
        ({"paragraph": "Rooms", "text": "a\nb"}, "one line"),
        ({"paragraph": "Rooms", "color": "red"}, "6-hex-digit"),
        ({"paragraph": "Rooms", "after": "Dates", "text": "x"}, "this one has paragraph, after"),
        ({"title": "x", "find": "Rooms", "replace": "y"}, "this one has find, title"),
        ({"title": "x", "bold": True}, "belong to a paragraph"),
        ({"title": "x", "replace": "y"}, "replace and remove need find"),
        ({"notes": "x", "add_notes": "y"}, "one of notes, add_notes"),
        ({"find_notes": "absent", "replace": "y"}, "not in the notes of slide 1"),
        ({"slide": 0, "paragraph": "Rooms", "bold": True}, "Slide 0 out of range"),
        ({"slide": 0, "find": "Rooms", "replace": "Halls", "notes": "x"}, "Slide 0 out of range"),
        ({"paragraph": "Rooms", "italic": True}, "italic"),
    ],
)
def test_an_unclear_paragraph_edit_is_refused(
    tmp_path: Path, entry: dict[str, Any], why: str
) -> None:
    path = _list_deck(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match=why):
        _edit(path, {"slide": 1, **entry})
    assert path.read_bytes() == before


def test_the_only_paragraph_of_a_text_is_emptied_and_its_link_may_go(tmp_path: Path) -> None:
    from pptx import Presentation

    path = _rich_deck(tmp_path)
    prs = Presentation(path)
    prs.slides[0].shapes.title.text_frame.text = "Prices"
    prs.slides[0].placeholders[1].text_frame.text = "More"
    prs.save(path)

    _edit(path, {"slide": 1, "paragraph": "Margin", "remove": True})

    assert "Margin" not in _body_xml(path, "cell") and "<a:p" in _body_xml(path, "cell")


def test_paragraphs_animated_one_by_one_are_not_added_or_removed(tmp_path: Path) -> None:
    path = _list_deck(tmp_path)
    tools: Any = _tools_by_name(tmp_path)
    tools["AddAnimation"](
        path="deck.pptx", slide=1, shape_index="1", animation="fade", by_paragraph=True
    )
    with pytest.raises(ValueError, match="animated one by one"):
        _edit(path, {"slide": 1, "after": "Rooms", "text": "Halls"})
    _edit(path, {"slide": 1, "paragraph": "Rooms", "text": "Halls"})
    assert _lines(path)[2] == ("Halls", 1, 18)


@pytest.mark.parametrize(
    "content,levels",
    [
        # Without an indent each line keeps the level at its place.
        ("- Money\n- People\n- Halls\n- Days", [0, 1, 1, 0]),
        ("- Budget\n- Staff first\n- Rooms\n- Dates", [0, 1, 1, 0]),
        # An indent says them all, with old and new words, also where words moved.
        ("- Budget\n- Rooms\n  - Staff first\n  - Dates", [0, 0, 1, 1]),
        ("- Budget\n    - Staff first\n        - Rooms\n- Dates", [0, 1, 2, 0]),
        ("1. One\n\t1. Two\n2. Three", [0, 1, 0]),
        # New lines beside old ones that stand as Read shows them.
        ("- Budget\n  - Rooms\n    - Halls\n- Days", [0, 1, 2, 0]),
        # Four spaces a level, with an old line that stayed at the top.
        ("- Budget\n    - Halls", [0, 1]),
    ],
)
def test_a_list_keeps_or_gets_its_levels(tmp_path: Path, content: str, levels: list[int]) -> None:
    path = _list_deck(tmp_path)
    result = _edit(path, {"slide": 1, "content": content})
    assert [level for _, level, _ in _lines(path)] == levels
    assert result["edits"][0]["written"]["levels"] == levels
    # A line at a level the text already had looks like that level's lines.
    for text, level, size in _lines(path):
        if text not in {line[0] for line in _LIST} and level < 2:
            assert size == {0: 24, 1: 18}[level], text


@pytest.mark.parametrize("levels", [(0, 1, 1, 0), (1, 0, 1, 1), (0, 2, 0, 3), (2, 2, 2, 2)])
def test_read_shows_levels_and_its_text_written_back_changes_nothing(
    tmp_path: Path, levels: tuple[int, ...]
) -> None:
    from pptx import Presentation

    from coscribe.tools.office.pptx.reading import render_slide

    path = _list_deck(tmp_path)
    prs = Presentation(path)
    body = prs.slides[0].placeholders[1].text_frame.paragraphs
    for paragraph, level in zip(body, levels, strict=True):
        paragraph.level = level
    prs.save(path)
    before = _lines(path)
    shown = render_slide(Presentation(path).slides[0]).split("\n", 1)[1]
    assert shown == "\n".join(
        f"{'  ' * level}- {text}" for level, (text, *_) in zip(levels, _LIST, strict=True)
    )
    result = _edit(path, {"slide": 1, "content": shown})
    assert result["receipt"]["requested"] == [] and _lines(path) == before


def test_a_level_too_deep_is_refused_and_an_own_indent_moves_with_it(tmp_path: Path) -> None:
    from pptx import Presentation

    path = _list_deck(tmp_path)
    deep = "\n".join(f"{'  ' * level}- {level}" for level in range(10))
    with pytest.raises(ValueError, match="9 levels"):
        _edit(path, {"slide": 1, "content": deep})
    prs = Presentation(path)
    for paragraph in prs.slides[0].placeholders[1].text_frame.paragraphs:
        paragraph.level = 0
        paragraph._p.get_or_add_pPr().set("marL", "285750")
    prs.save(path)
    _edit(path, {"slide": 1, "content": "- Budget\n  - Rooms"})
    body = Presentation(path).slides[0].placeholders[1].text_frame
    assert [p._p.pPr.get("marL") for p in body.paragraphs] == ["285750", "742950"]


def test_content_fills_the_body_that_the_layout_has_and_the_slide_lacks(tmp_path: Path) -> None:
    from pptx import Presentation

    path = _list_deck(tmp_path, slides=2)
    prs = Presentation(path)
    for slide in prs.slides:
        body = slide.placeholders[1]._element
        body.getparent().remove(body)
    prs.slides[1].shapes.add_textbox(3_000_000, 3_000_000, 900_000, 900_000)
    prs.save(path)

    _edit(path, {"slide": 1, "content": "- What did you learn?"})

    assert _lines(path) == [("What did you learn?", 0, None)]
    # Something else stands where the body would go.
    with pytest.raises(ValueError, match="no content placeholder"):
        _edit(path, {"slide": 2, "content": "- What did you learn?"})
