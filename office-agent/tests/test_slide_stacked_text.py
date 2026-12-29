"""A copy of the Q3 cover from the model's recorded English demo, through the panel."""

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import save_slide, slide_parts, step_history
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit import _deck
from .test_local_slide_edit import _parts

# Two adjacent anonymous lines also appear below the title. Giving either
# continuation a probe ID breaks its pair, even when editing the small heading.
_COVER = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"
         font-family="Arial, Microsoft YaHei">
  <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
  <text x="64" y="88" font-size="14"
         fill="#B4342C" letter-spacing="2">QUARTERLY BUSINESS REVIEW</text>
  <text id="title" x="64" y="196"
         font-family="Georgia" font-size="52" fill="#1E293B">Q3 2026 closed at $13.38M —</text>
  <text x="64" y="258" font-family="Georgia"
         font-size="52" fill="#1E293B">57.4% of plan, 37.2% below Q2</text>
  <g id="summary">
    <text x="64" y="318" font-size="22"
         fill="#334155">All five regions missed plan. Gross margin held at 35.87%,</text>
    <text x="64" y="352" font-size="22"
         fill="#334155">so the quarter's shortfall is volume, not pricing.</text>
  </g>
  <line x1="64" y1="470" x2="1216" y2="470" stroke="#D8DEE5" stroke-width="1"/>
</svg>"""


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("QUARTERLY BUSINESS REVIEW", "QUARTERLY BUSINESS REPORT"),
        ("37.2% below Q2", "37.2% below Q1"),
        ("volume, not pricing", "volume, not prices"),
        ("color:#334155", "color:#278038"),
        ("color:#B4342C", "color:#278038"),
    ],
)
def test_stacked_text_keeps_its_group_and_only_changes_one_slide(
    tmp_path: Path, old: str, new: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _COVER), ("02.svg", _COVER))
    before, original = _parts(deck), deck.read_bytes()
    read = slide_parts(deck, 1, tmp_path, bind_objects=True)
    assert old in read["source"]
    result = save_slide(
        deck,
        1,
        version=read["version"],
        resource_root=tmp_path,
        source=read["source"].replace(old, new),
        removed_ids=[],
    )
    assert result["name"] == "02.svg"
    assert new in slide_parts(deck, 1, tmp_path)["source"]
    assert not result["receipt"]["unverified"]
    assert "probe-" not in (tmp_path / "pages/02.svg").read_text(encoding="utf-8")
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide2.xml"]
    assert "summary" in [s.name for s in Presentation(deck).slides[1].shapes]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    assert (tmp_path / "pages/02.svg").read_text(encoding="utf-8") == _COVER
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


def test_move_joined_lines_together(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("cover.svg", _COVER))
    read = slide_parts(deck, 0, tmp_path, bind_objects=True)
    section = ET.fromstring(read["source"])
    text = next(p for p in section if (p.text or "").startswith("All five"))
    _, _, rest = text.attrib["style"].partition(";")
    text.set("style", "left:124.68px;" + rest)
    result = save_slide(
        deck,
        0,
        version=read["version"],
        resource_root=tmp_path,
        source=ET.tostring(section, encoding="unicode"),
        removed_ids=[],
    )
    assert result["name"] == "cover.svg"
    found = slide_parts(deck, 0, tmp_path)["source"]
    assert "left:124.68px;" in found
    assert "35.87%,<br/>so the quarter" in found
