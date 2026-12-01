"""A dashed line in the built deck is one of PowerPoint's dash styles when the page's pattern is
near one (`tools/office/pptx/engine/dashes.py`), and keeps its own lengths when it is not."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from coscribe.tools.office.pptx.engine import compile_pages
from coscribe.tools.office.pptx.engine.dashes import nearest_preset

_SVG = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"'


def _slide(tmp_path: Path, body: str) -> str:
    page = f'<svg {_SVG}><text id="title" x="40" y="60" font-size="32">Dashes</text>{body}</svg>'
    out = tmp_path / "deck.pptx"
    report = compile_pages([("P01", page)], out)
    assert report.ok, report.errors()
    with zipfile.ZipFile(out) as deck:
        return deck.read("ppt/slides/slide1.xml").decode()


@pytest.mark.parametrize(
    ("lengths", "preset"),
    [
        ((1.0, 1.0), "sysDot"),
        ((5.0, 3.2), "dash"),
        ((3.0, 1.2), "sysDash"),
        ((1.0, 3.0), "dot"),
        ((8.0, 4.0), "lgDash"),
        ((4.0, 3.0, 1.0, 3.0), "dashDot"),
        ((8.0, 3.0, 1.0, 3.0, 1.0, 3.0), "lgDashDotDot"),
    ],
)
def test_a_pattern_near_a_preset_is_that_preset(lengths: tuple[float, ...], preset: str) -> None:
    assert nearest_preset(lengths) == preset


@pytest.mark.parametrize("lengths", [(20.0, 10.0), (1.0, 12.0), (4.0, 3.0, 1.0), (0.0, 2.0), ()])
def test_a_pattern_far_from_every_preset_has_none(lengths: tuple[float, ...]) -> None:
    assert nearest_preset(lengths) is None


def test_a_dashed_box_and_arrow_on_a_page_are_preset_dashes(tmp_path: Path) -> None:
    # 8 5.09 at 1.6 px is 5 x 3.2 line widths, which PowerPoint calls "dash".
    xml = _slide(
        tmp_path,
        '<defs><marker id="m" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
        '<path d="M0,0 L6,3 L0,6 Z" fill="#2C63BE"/></marker></defs>'
        '<rect x="600" y="230" width="180" height="50" rx="10" fill="none" stroke="#2C63BE"'
        ' stroke-width="1.6" stroke-dasharray="8 5.09"/>'
        '<line x1="700" y1="290" x2="700" y2="340" stroke="#2C63BE" stroke-width="1.6"'
        ' stroke-dasharray="8 5.09" marker-end="url(#m)"/>',
    )
    assert xml.count('<a:prstDash val="dash"/>') == 2
    assert "custDash" not in xml


def test_a_pattern_no_preset_is_near_keeps_its_own_lengths(tmp_path: Path) -> None:
    xml = _slide(
        tmp_path,
        '<line x1="100" y1="300" x2="900" y2="300" stroke="#333333" stroke-width="1"'
        ' stroke-dasharray="20 10"/>',
    )
    assert '<a:custDash><a:ds d="2000000" sp="1000000"/></a:custDash>' in xml
