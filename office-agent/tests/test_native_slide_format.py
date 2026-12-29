"""Native formatting preserves text, shape effects, links and unrelated package parts."""

import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest
from coscribe_pptx import VerificationError, editing
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

from .test_deck_native_edit import _deck, _edit, _read
from .test_local_slide_edit import _parts

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_LINK = "https://example.org/q3"


def _sample(tmp_path: Path) -> Path:
    deck = _deck(tmp_path)
    prs = Presentation(deck)
    title = prs.slides[0].shapes[0]
    title.text = "Q3 销售额 1,557.1 万元"
    first = title.text_frame.paragraphs[0].runs[0]
    first.hyperlink.address = _LINK
    first.font.italic = True
    look = first._r.get_or_add_rPr()
    look.set("lang", "zh-CN")
    props = title._element.xpath("./p:spPr")[0]
    effects = etree.SubElement(props, _A + "effectLst")
    glow = etree.SubElement(effects, _A + "glow", rad="114300")
    etree.SubElement(glow, _A + "srgbClr", val="F97316")
    prs.save(deck)
    return deck


def test_native_paragraph_font_and_alignment_survive_reopen_and_undo(tmp_path: Path) -> None:
    deck = _sample(tmp_path)
    original, old = deck.read_bytes(), _parts(deck)
    style = {
        "bold": True,
        "italic": False,
        "underline": True,
        "sizePt": 27.5,
        "color": "#1D4ED8",
        "align": "center",
        "font": "Aptos",
    }
    assert "format" in _read(deck)["slides"][0]["objects"][0]["actions"]
    result = _edit(deck, "format", json.dumps(style))
    assert result["receipt"]["requested"] == ["text_format slide 1 shape 2"]
    assert not result["receipt"]["collateral"]
    new = _parts(deck)
    assert old.keys() == new.keys()
    assert [k for k in old if old[k] != new[k]] == ["ppt/slides/slide1.xml"]
    shape = Presentation(deck).slides[0].shapes[0]
    run = shape.text_frame.paragraphs[0].runs[0]
    assert run.font.bold and not run.font.italic and run.font.underline
    assert run.font.name == "Aptos" and run.font.size.pt == 27.5
    assert str(run.font.color.rgb) == "1D4ED8" and run.hyperlink.address == _LINK
    assert shape._element.xpath(".//a:glow/@rad") == ["114300"]
    assert shape._element.xpath(".//a:pPr/@algn") == ["ctr"]
    assert run._r.rPr.get("lang") == "zh-CN"
    done = deck.read_bytes()
    _edit(deck, "undo")
    assert deck.read_bytes() == original
    _edit(deck, "redo")
    assert deck.read_bytes() == done


def test_partial_format_keeps_each_link_and_the_words_outside_it(tmp_path: Path) -> None:
    deck = _sample(tmp_path)
    original = deck.read_bytes()
    _edit(deck, "format", json.dumps({"selection": [3, 6], "bold": True, "sizePt": 35}))
    shape = Presentation(deck).slides[0].shapes[0]
    left, selected, right = shape.text_frame.paragraphs[0].runs
    assert (left.text, selected.text, right.text) == ("Q3 ", "销售额", " 1,557.1 万元")
    assert selected.font.bold and selected.font.size.pt == 35
    for run in (left, selected, right):
        assert run.hyperlink.address == _LINK and run.font.italic
    for run in (left, right):
        assert run.font.bold is None and run.font.size is None
    _edit(deck, "format", json.dumps({"selection": [0, 6], "italic": False}))
    runs = Presentation(deck).slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert [r.font.italic for r in runs] == [False, False, True]
    _edit(deck, "undo")
    _edit(deck, "undo")
    assert deck.read_bytes() == original


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"unknown": True},
        {"bold": 1},
        {"sizePt": -2},
        {"sizePt": 9999},
        {"color": "theme"},
        {"align": "bad"},
        {"font": "\x00"},
        {"selection": [0, 0], "bold": True},
        {"selection": [0, 1000], "italic": True},
    ],
)
def test_bad_format_is_not_a_reason_to_rewrite_the_file(tmp_path: Path, change: dict) -> None:
    deck = _sample(tmp_path)
    before = deck.read_bytes()
    with pytest.raises(ValueError):
        _edit(deck, "format", json.dumps(change))
    assert before == deck.read_bytes()


def test_a_format_cannot_smuggle_in_a_word_change(tmp_path: Path) -> None:
    deck = _sample(tmp_path)
    before = deck.read_bytes()
    write = editing.write_parts

    def corrupt(package, result, changes):
        changed = dict(changes)
        key = "ppt/slides/slide1.xml"
        changed[key] = changed[key].replace(b"Q3", b"Q4")
        assert changed[key] != changes[key]
        write(package, result, changed)

    with patch.object(editing, "write_parts", corrupt), pytest.raises(VerificationError):
        _edit(deck, "format", '{"bold":true,"selection":[3,6]}')
    assert deck.read_bytes() == before


@pytest.mark.parametrize("first", ["text", "format"])
def test_one_batch_cannot_claim_both_words_and_run_boundaries(tmp_path: Path, first: str) -> None:
    """Splitting a run invalidates whole-text replacement on the inspected shape."""
    deck = _sample(tmp_path)
    original = deck.read_bytes()
    snapshot = editing.inspect_deck(original)
    page = snapshot.slides[0]
    target = page.objects[0].id
    words = editing.EditOperation(page.id, "text", target, "New label")
    emphasis = editing.EditOperation(page.id, "format", target, '{"selection":[3,6],"bold":true}')
    actions = [words, emphasis] if first == "text" else [emphasis, words]
    with pytest.raises(ValueError, match="separate revisions"):
        editing.edit_deck(original, snapshot.revision, actions)
    assert deck.read_bytes() == original


def test_selection_keeps_paragraph_breaks_and_skips_an_empty_line(tmp_path: Path) -> None:
    deck = _sample(tmp_path)
    prs = Presentation(deck)
    title = prs.slides[0].shapes[0]
    title.text = "Q3📈\n\n销售额"
    title.text_frame.paragraphs[0].runs[0].hyperlink.address = _LINK
    prs.save(deck)
    original = deck.read_bytes()
    before = _parts(deck)
    _edit(deck, "format", '{"selection":[2,6],"bold":true}')
    view = Presentation(deck).slides[0].shapes[0]
    assert view.text == "Q3📈\n\n销售额"
    first, empty, last = view.text_frame.paragraphs
    assert [r.text for r in first.runs] == ["Q3", "📈"]
    assert [r.text for r in last.runs] == ["销", "售额"]
    assert empty.text == ""
    assert not first.runs[0].font.bold and first.runs[1].font.bold
    assert last.runs[0].font.bold and not last.runs[1].font.bold
    assert all(r.hyperlink.address == _LINK for r in first.runs)
    after = _parts(deck)
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    _edit(deck, "undo")
    assert original == deck.read_bytes()


def test_a_paragraph_boundary_alone_has_no_run_to_format(tmp_path: Path) -> None:
    deck = _sample(tmp_path)
    prs = Presentation(deck)
    prs.slides[0].shapes[0].text = "Q3\nRevenue"
    prs.save(deck)
    original = deck.read_bytes()
    with pytest.raises(ValueError, match="Invalid text selection"):
        _edit(deck, "format", '{"selection":[2,3],"bold":true}')
    assert deck.read_bytes() == original


def test_a_split_cannot_authorise_different_serialised_words(tmp_path: Path) -> None:
    deck = _sample(tmp_path)
    before = deck.read_bytes()
    serialise = editing._xml

    def changed_words(node):
        content = serialise(node)
        assert b"Q3" in content
        return content.replace(b"Q3", b"Q4")

    with patch.object(editing, "_xml", changed_words), pytest.raises(VerificationError):
        _edit(deck, "format", '{"bold":true,"selection":[3,6]}')
    assert deck.read_bytes() == before


def _with_hover(tmp_path: Path, *, empty: bool = False) -> tuple[Path, str]:
    deck = _sample(tmp_path)
    prs = Presentation(deck)
    slide = prs.slides[0]
    props = slide.shapes[0].text_frame.paragraphs[0].runs[0]._r.rPr
    other = slide.part.relate_to(_LINK + "/hover", RT.HYPERLINK, is_external=True)
    hover = etree.SubElement(props, _A + "hlinkMouseOver", tooltip="Open the figures")
    hover.set(qn("r:id"), other)
    if empty:
        run = props.getparent()
        end = deepcopy(run)
        end.find(_A + "t").text = ""
        run.addnext(end)
    prs.save(deck)
    return deck, other


def test_click_and_hover_still_cover_each_piece_of_a_split_run(tmp_path: Path) -> None:
    deck, other = _with_hover(tmp_path)
    original = deck.read_bytes()

    _edit(deck, "format", '{"bold":true,"selection":[3,6]}')
    runs = Presentation(deck).slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert [r.text for r in runs] == ["Q3 ", "销售额", " 1,557.1 万元"]
    for run in runs:
        assert run.hyperlink.address == _LINK
        link = run._r.rPr.find(_A + "hlinkMouseOver")
        assert link.get(qn("r:id")) == other and link.get("tooltip") == "Open the figures"
    _edit(deck, "undo")
    assert deck.read_bytes() == original


def test_a_link_cannot_disappear_from_the_selected_characters(tmp_path: Path) -> None:
    deck = _sample(tmp_path)
    before = deck.read_bytes()
    serialise = editing._xml

    def drop_middle_link(node):
        links = node.xpath(".//a:rPr/a:hlinkClick")
        assert len(links) == 3
        links[1].getparent().remove(links[1])
        return serialise(node)

    with patch.object(editing, "_xml", drop_middle_link), pytest.raises(VerificationError):
        _edit(deck, "format", '{"bold":true,"selection":[3,6]}')
    assert deck.read_bytes() == before


def test_actions_on_an_empty_run_cannot_be_absorbed_by_its_neighbour(tmp_path: Path) -> None:
    deck, _ = _with_hover(tmp_path, empty=True)
    before = deck.read_bytes()
    serialise = editing._xml

    def drop_empty_links(node):
        final = node.xpath(".//a:rPr[a:hlinkMouseOver]")[-1]
        assert not final.getparent().find(_A + "t").text
        for link in final.xpath("./a:hlinkClick|./a:hlinkMouseOver"):
            final.remove(link)
        return serialise(node)

    with patch.object(editing, "_xml", drop_empty_links), pytest.raises(VerificationError):
        _edit(deck, "format", '{"bold":true,"selection":[3,6]}')
    assert deck.read_bytes() == before
