"""A section's line goes down to the right, or rises to the right with data-direction="up"; a
line may be flat (zero height or width). A straight line, from a section or a page, is
PowerPoint's own line shape (`tools/office/pptx/engine/lines.py`)."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from coscribe.tools.office.pptx.engine import build_deck, compile_pages


def _points(tmp_path: Path, attrs: str, style: str) -> list[tuple[int, int]]:
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "01.html").write_text(
        f'<section><x-shape data-shape="line"{attrs} style="{style};border:4px solid #C2410C"/>'
        "</section>",
        encoding="utf-8",
    )
    report = build_deck(pages, tmp_path / "o.pptx", resource_root=tmp_path)
    assert report.ok, [e for page in report.pages for e in page.errors]
    with zipfile.ZipFile(tmp_path / "o.pptx") as pptx:
        xml = pptx.read("ppt/slides/slide1.xml").decode()
    return _ends(xml)


def _ends(xml: str) -> list[tuple[int, int]]:
    """The two ends of the slide's first line shape, from its box and flips."""
    shape = re.search(
        r'<a:xfrm([^>]*)>\s*<a:off x="(\d+)" y="(\d+)"/>\s*<a:ext cx="(\d+)" cy="(\d+)"/>'
        r'\s*</a:xfrm>\s*<a:prstGeom prst="line">',
        xml,
    )
    assert shape is not None, xml
    flips, x, y, cx, cy = shape[1], *(int(v) for v in shape.groups()[1:])
    xs, ys = [x, x + cx], [y, y + cy]
    if 'flipH="1"' in flips:
        xs.reverse()
    if 'flipV="1"' in flips:
        ys.reverse()
    return [(xs[0], ys[0]), (xs[1], ys[1])]


BOX = "left:200px;top:300px;width:400px;height:200px"


def test_a_line_goes_down_to_the_right_by_default(tmp_path: Path) -> None:
    (x1, y1), (x2, y2) = _points(tmp_path, "", BOX)[:2]
    assert x2 > x1 and y2 > y1


def test_a_line_that_rises_starts_low_and_ends_high(tmp_path: Path) -> None:
    (x1, y1), (x2, y2) = _points(tmp_path, ' data-direction="up"', BOX)[:2]
    assert x2 > x1 and y2 < y1


def test_a_flat_line_is_allowed_for_a_line_only(tmp_path: Path) -> None:
    (x1, y1), (x2, y2) = _points(tmp_path, "", "left:200px;top:300px;width:400px;height:0px")[:2]
    assert abs(y1 - y2) <= 1 and x2 > x1  # a flat line keeps one EMU across
    pages = tmp_path / "bad"
    pages.mkdir()
    (pages / "01.html").write_text(
        '<section><x-shape data-shape="rect" data-direction="up" style="left:0px;top:0px;'
        'width:100px;height:100px;background:#FF0000"/></section>',
        encoding="utf-8",
    )
    report = build_deck(pages, tmp_path / "bad.pptx", resource_root=tmp_path)
    assert not report.ok
    assert any("data-direction" in e for page in report.pages for e in page.errors)


_SVG = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720"'
_PX = 9525


def _page_xml(tmp_path: Path, body: str) -> str:
    page = f'<svg {_SVG}><text id="title" x="40" y="60" font-size="32">Lines</text>{body}</svg>'
    out = tmp_path / "deck.pptx"
    report = compile_pages([("P01", page)], out)
    assert report.ok, report.errors()
    with zipfile.ZipFile(out) as pptx:
        return pptx.read("ppt/slides/slide1.xml").decode()


def _shapes(xml: str, name: str) -> list[str]:
    """The shapes whose name matches the pattern `name` (the emitter names a line by kind)."""
    pattern = rf'<p:sp>\s*<p:nvSpPr>\s*<p:cNvPr id="\d+" name="{name}"/>.*?</p:sp>'
    return re.findall(pattern, xml, re.S)


def _shape(xml: str, name: str) -> str:
    found = _shapes(xml, name)
    assert len(found) == 1, name
    return found[0]


def test_a_plain_line_on_a_page_is_a_line_with_its_ends_kept(tmp_path: Path) -> None:
    xml = _page_xml(
        tmp_path,
        '<line id="rising" x1="100" y1="400" x2="300" y2="300" stroke="#000000" stroke-width="2"/>'
        '<line id="flat" x1="500" y1="200" x2="400" y2="200" stroke="#000000" stroke-width="2"/>',
    )
    rising, flat = _shapes(xml, r"Line \d+")
    assert _ends(rising) == [(100 * _PX, 400 * _PX), (300 * _PX, 300 * _PX)]
    (x1, y1), (x2, y2) = _ends(flat)
    assert (x1, x2) == (500 * _PX, 400 * _PX) and y1 == 200 * _PX and abs(y2 - y1) <= 1


def test_a_one_segment_path_is_a_line_and_a_bent_or_filled_one_is_not(tmp_path: Path) -> None:
    xml = _page_xml(
        tmp_path,
        '<path id="straight" d="M 100 500 L 400 500" stroke="#333333" fill="none"/>'
        '<path id="bent" d="M 100 600 L 300 600 L 360 680" stroke="#333333" fill="none"/>'
        '<path id="filled" d="M 600 500 L 700 600" stroke="#333333" fill="#FF0000"/>',
    )
    assert 'prst="line"' in _shape(xml, "straight")
    assert "custGeom" in _shape(xml, "bent") and "custGeom" in _shape(xml, "filled")
