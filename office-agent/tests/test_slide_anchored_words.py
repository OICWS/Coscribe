"""Word edits preserve the alignment point on the page and inside the actual PPTX."""

from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import save_slide, slide_parts, step_history
from coscribe.tools.office.pptx.engine import build_deck, local_edit
from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _TITLE, _parts, _writes

# The monthly labels and page number from the model's recorded English Q3 cover.
_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
font-family="Arial, Microsoft YaHei">
  <text x="64" y="88" font-size="14" fill="#B4342C">QUARTERLY BUSINESS REVIEW</text>
  <g id="monthly">
    <rect x="885" y="188" width="76" height="234" fill="#1E293B"/>
    <text x="923" y="172" font-size="15" fill="#1E293B" text-anchor="middle">4.57</text>
    <text x="923" y="454" font-size="15" fill="#64748B" text-anchor="middle">Jul</text>
    <text x="1033" y="454" font-size="15" fill="#64748B" text-anchor="middle">Aug</text>
    <text x="1143" y="454" font-size="15" fill="#64748B" text-anchor="middle">Sep</text>
  </g>
  <text id="page" x="1216" y="694" font-size="13" fill="#64748B" text-anchor="end">1</text>
</svg>"""


def _position(deck: Path, word: str, side: str) -> tuple[int, int, int]:
    slide = Presentation(deck).slides[0]
    group = next(s for s in slide.shapes if s.name == "monthly")
    items = slide.shapes if side == "end" else group.shapes
    target = next(s for s in items if s.has_text_frame and s.text == word)
    # Twice the position keeps half-EMU centres integral.
    return (
        2 * target.left + (2 if side == "end" else 1) * target.width,
        target.top,
        target.height,
    )


@pytest.mark.parametrize(
    ("side", "old", "new"),
    [("middle", "Jul", "July"), ("middle", "4.57", "11.618"), ("end", "1", "17")],
)
def test_change_words_without_moving_the_anchor(
    tmp_path: Path, side: str, old: str, new: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _TITLE))
    original, before = deck.read_bytes(), _parts(deck)
    left, top, height = _position(deck, old, side)
    panel = slide_parts(deck, 0, tmp_path, bind_objects=True)
    changed = panel["source"].replace(f">{old}</p>", f">{new}</p>")
    assert changed != panel["source"]
    result = save_slide(
        deck, 0, source=changed, version=panel["version"], resource_root=tmp_path, removed_ids=[]
    )
    assert result["name"] == "01.svg"
    page = ET.parse(tmp_path / "pages" / "01.svg")
    assert any(t.text == new and t.get("text-anchor") == side for t in page.iterfind(".//{*}text"))
    assert _position(deck, new, side) == pytest.approx((left, top, height), rel=0, abs=3)
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    assert new in slide_parts(deck, 0, tmp_path)["source"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


@pytest.mark.parametrize("planned", [True, False])
def test_a_compiler_shift_is_not_an_alignment_change(tmp_path: Path, planned: bool) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _TITLE))
    before = _snapshot(tmp_path)
    panel = slide_parts(deck, 0, tmp_path, bind_objects=True)
    request = dict(
        source=panel["source"].replace(">Jul</p>", ">July</p>"),
        version=panel["version"],
        resource_root=tmp_path,
        removed_ids=[],
    )
    compile_page = local_edit.compile_sources

    def shifted(texts, *args, **kwargs):
        name, svg = texts[0]
        if ">July</text>" in svg and (planned or _writes(*args)):
            svg = svg.replace('x="923" y="454"', 'x="925" y="454"')
        return compile_page([(name, svg)], *args, **kwargs)

    with patch.object(local_edit, "compile_sources", side_effect=shifted):
        if planned:
            # The normal full build handles edits that fail the local trial.
            assert save_slide(deck, 0, **request)["name"] == "01.html"
            return
        with pytest.raises(UnexpectedChange):
            save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before
