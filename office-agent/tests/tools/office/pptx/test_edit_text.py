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
