"""The deck engine's compiler (`tools/office/pptx/engine`): SVG pages in, native shapes out.

The copied emitter (`tools/_native_svg/`) is pinned through these pages rather than line by
line: what a page asks for (a run, a line break, a named group, a title, a background, an
image) must come out as the PowerPoint object a user can select and edit.
"""

from __future__ import annotations

import difflib
import io
import math
import os
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pptx import Presentation

from coscribe.tools.office.pptx.engine import compile_pages

from .pptx_canonical import canonical_parts

GOLDEN = Path(__file__).parent / "golden" / "engine" / "basic.txt"
_SVG = (
    'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" font-family="Microsoft YaHei, Arial"'
)

COVER = f"""<svg {_SVG} data-pptx-page-role="cover">
  <rect x="0" y="0" width="1280" height="720" fill="#0F2A44"/>
  <g id="header" data-pptx-bounds="80 260 1000 200">
    <rect x="80" y="300" width="6" height="120" fill="#F2A541"/>
    <text id="title" x="110" y="350" font-size="48" font-weight="bold"
          fill="#FFFFFF">第三季度经营回顾</text>
    <text x="110" y="405" font-size="24" fill="#C9D6E3">营收增长 <tspan fill="#F2A541"
          font-weight="bold">12%</tspan>，新市场落地<tspan x="110" dy="36">第二行说明</tspan></text>
  </g>
</svg>"""

CARDS = f"""<svg {_SVG} data-pptx-page-role="content">
  <defs>
    <linearGradient id="band" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#1A73E8"/><stop offset="100%" stop-color="#0D47A1"/>
    </linearGradient>
    <filter id="soft" x="-15%" y="-20%" width="130%" height="150%">
      <feDropShadow dx="0" dy="6" stdDeviation="8" flood-color="#000000" flood-opacity="0.10"/>
    </filter>
  </defs>
  <text id="title" x="64" y="90" font-size="36" font-weight="bold" fill="#1E2A36">区域表现</text>
  <rect x="64" y="120" width="1152" height="8" fill="url(#band)"/>
  <g id="card-east" transform="translate(64 160)" data-pptx-bounds="64 160 360 200">
    <rect x="0" y="0" width="360" height="200" rx="12" fill="#FFFFFF" filter="url(#soft)"/>
    <text x="24" y="60" font-size="20" fill="#5B6B7B">华东</text>
    <text x="24" y="130" font-size="48" font-weight="bold" fill="#1A73E8">5,410</text>
  </g>
</svg>"""


def _compile(tmp_path: Path, pages: list[tuple[str, str]], **kwargs: object) -> tuple[Path, object]:
    out = tmp_path / "deck.pptx"
    report = compile_pages(pages, out, **kwargs)  # type: ignore[arg-type]
    return out, report


def test_text_keeps_its_runs_and_line_breaks_in_one_frame(tmp_path: Path) -> None:
    out, report = _compile(tmp_path, [("P01", COVER)])

    assert report.ok, report.errors()
    shapes = Presentation(str(out)).slides[0].shapes
    header = next(s for s in shapes if s.name == "header")
    subtitle = next(s for s in header.shapes if s.has_text_frame and "营收" in s.text_frame.text)
    runs = [r for p in subtitle.text_frame.paragraphs for r in p.runs]
    assert [r.text for r in runs if r.font.bold] == ["12%"]
    assert subtitle.text_frame.text.replace("\x0b", "\n").splitlines()[-1] == "第二行说明"


def test_the_title_text_becomes_the_title_placeholder_outside_its_group(tmp_path: Path) -> None:
    out, report = _compile(tmp_path, [("P01", COVER), ("P02", CARDS)])

    assert report.ok, report.errors()
    slides = Presentation(str(out)).slides
    assert [s.shapes.title.text for s in slides] == ["第三季度经营回顾", "区域表现"]
    header = next(s for s in slides[0].shapes if s.name == "header")
    assert all(s.name != "title" for s in header.shapes)


def test_groups_keep_their_ids_and_translate_moves_their_children(tmp_path: Path) -> None:
    out, report = _compile(tmp_path, [("P02", CARDS)])

    assert report.ok, report.errors()
    card = next(s for s in Presentation(str(out)).slides[0].shapes if s.name == "card-east")
    assert len(card.shapes) == 3
    assert card.left == 64 * 9525 and card.top == 160 * 9525


def test_gradient_and_shadow_become_native_fills_and_effects(tmp_path: Path) -> None:
    out, report = _compile(tmp_path, [("P02", CARDS)])

    assert report.ok, report.errors()
    xml = Presentation(str(out)).slides[0]._element.xml
    assert "<a:gradFill" in xml and "<a:outerShdw" in xml


def test_a_full_canvas_solid_rectangle_drawn_first_is_the_background(tmp_path: Path) -> None:
    out, report = _compile(tmp_path, [("P01", COVER)])

    slide = Presentation(str(out)).slides[0]
    assert report.ok, report.errors()
    assert 'srgbClr val="0F2A44"' in slide._element.cSld.bg.xml
    assert not any(s.width == 1280 * 9525 and s.height == 720 * 9525 for s in slide.shapes)


def test_an_image_is_embedded_and_one_outside_the_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "pages").mkdir()
    Image.new("RGB", (40, 20), "#C00000").save(tmp_path / "pages" / "red.png")
    Image.new("RGB", (40, 20), "#00C000").save(tmp_path / "green.png")
    picture = '<image href="{}" x="10" y="10" width="400" height="200"/>'
    inside = f"<svg {_SVG}>{picture.format('red.png')}</svg>"
    outside = f"<svg {_SVG}>{picture.format('../green.png')}</svg>"

    out, report = _compile(
        tmp_path, [("in", inside), ("out", outside)], resource_root=tmp_path / "pages"
    )

    slides = Presentation(str(out)).slides
    pictures = [s for s in slides[0].shapes if s.shape_type == 13]
    assert len(pictures) == 1 and pictures[0].image.size == (40, 20)
    assert not report.pages[0].errors
    assert report.pages[1].errors


_ASVG = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def test_an_svg_picture_keeps_its_file_and_carries_a_png_for_older_readers(tmp_path: Path) -> None:
    logo = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 64">'
        '<circle cx="32" cy="32" r="26" fill="#0F766E"/></svg>'
    )
    (tmp_path / "logo.svg").write_text(logo, encoding="utf-8")
    page = f'<svg {_SVG}><image href="logo.svg" x="64" y="44" width="150" height="40"/></svg>'

    out, report = _compile(tmp_path, [("p1", page)], svg_dir=tmp_path)

    assert report.ok, report.errors()
    picture = next(s for s in Presentation(str(out)).slides[0].shapes if s.shape_type == 13)
    fallback = Image.open(io.BytesIO(picture.image.blob))
    assert fallback.format == "PNG" and fallback.size == (600, 160)
    svg_blip = next(picture._element.iter(f"{{{_ASVG}}}svgBlip"))
    svg_rid = svg_blip.get(f"{{{_REL}}}embed")
    svg_part = picture.part.related_part(svg_rid)
    assert svg_part.content_type == "image/svg+xml" and svg_part.blob.decode() == logo


def test_problems_are_reported_per_page_and_the_other_pages_still_compile(tmp_path: Path) -> None:
    broken = f"""<svg {_SVG}>
      <foreignObject x="0" y="0" width="10" height="10"/>
      <g id="spun" transform="rotate(30)">
        <rect x="0" y="0" width="10" height="10" fill="#000000"/>
      </g>
      <rect x="0" y="0" width="10" height="10" fill="#000000"/>
      <defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="64" y1="0" x2="624" y2="0">
        <stop offset="0" stop-color="#000000"/><stop offset="1" stop-color="#FFFFFF"/>
      </linearGradient></defs>
    </svg>"""

    out, report = _compile(tmp_path, [("P01", COVER), ("bad", broken), ("xml", "<svg")])

    assert [bool(p.errors) for p in report.pages] == [False, True, True]
    errors = " ".join(report.pages[1].errors)
    assert "foreignObject" in errors and "spun" in errors and "userSpaceOnUse" in errors
    assert report.pages[1].shapes == 1
    assert len(Presentation(str(out)).slides) == 3


def test_a_pages_notes_become_its_speaker_notes_and_are_not_drawn(tmp_path: Path) -> None:
    notes = '<desc id="notes">\n    先讲华东的增长。\n\n    再说明新市场的进度。\n  </desc>'
    page = COVER.replace("</svg>", f"  {notes}\n</svg>")

    out, report = _compile(tmp_path, [("P01", page), ("P02", CARDS)])

    assert report.ok, report.errors()
    first, second = Presentation(str(out)).slides
    paragraphs = first.notes_slide.notes_text_frame.paragraphs
    assert [p.text for p in paragraphs] == ["先讲华东的增长。", "再说明新市场的进度。"]
    assert not any("华东的增长" in s.text_frame.text for s in first.shapes if s.has_text_frame)
    assert not second.has_notes_slide


def test_an_icon_is_drawn_at_its_box_in_its_colour(tmp_path: Path) -> None:
    icon = (
        '<use id="export" data-icon="ship" x="100" y="200" width="72" height="72" '
        'stroke="#0E3A66"/>'
    )
    page = CARDS.replace("</svg>", f"  {icon}\n</svg>")

    out, report = _compile(tmp_path, [("P01", page)])

    assert report.ok, report.errors()
    shape = next(s for s in Presentation(str(out)).slides[0].shapes if s.name == "export")
    paths = [p for g in shape.shapes for p in getattr(g, "shapes", [g])]
    assert paths and all(str(p.line.color.rgb) == "0E3A66" for p in paths)
    assert all(abs(p.line.width.pt - 4.5) < 0.1 for p in paths)  # 2 px on 24 px, drawn at 72 px
    assert 100 <= shape.left / 9525 and shape.left / 9525 + shape.width / 9525 <= 172 + 2


def test_an_unknown_icon_is_an_error_naming_the_nearest(tmp_path: Path) -> None:
    page = CARDS.replace("</svg>", '  <use data-icon="shipp" x="0" y="0" width="24"/>\n</svg>')

    _out, report = _compile(tmp_path, [("P01", page)])

    (error,) = report.errors()
    assert 'no icon named "shipp"' in error and "ship" in error.split("near:")[1]


def test_a_compiled_deck_matches_its_golden(tmp_path: Path) -> None:
    out, report = _compile(tmp_path, [("P01", COVER), ("P02", CARDS)])
    assert report.ok, report.errors()
    parts = canonical_parts(out)
    actual = "".join(
        f"=== {name}\n{text}\n"
        for name, text in sorted(parts.items())
        if name.startswith("ppt/slides/")
    )

    if os.environ.get("UPDATE_GOLDENS") == "1":
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(actual, encoding="utf-8")
    expected = GOLDEN.read_text(encoding="utf-8")
    diff = "\n".join(difflib.unified_diff(expected.splitlines(), actual.splitlines(), lineterm=""))
    assert actual == expected, (
        f"UPDATE_GOLDENS=1 pytest {__file__} and commit the diff:\n{diff[:4000]}"
    )


@pytest.mark.parametrize("box", ["0 0 1280", "10 0 1280 720", "0 0 1280.5 720"])
def test_the_canvas_must_be_a_whole_pixel_viewbox_at_the_origin(tmp_path: Path, box: str) -> None:
    page = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}">'
        '<rect x="1" y="1" width="2" height="2"/></svg>'
    )

    _out, report = _compile(tmp_path, [("P01", page)])

    assert report.pages[0].errors


def test_pictures_in_sibling_groups_keep_their_own_images(tmp_path: Path) -> None:
    Image.new("RGB", (120, 80), "#FF0000").save(tmp_path / "store.png")
    Image.new("RGB", (120, 80), "#0000FF").save(tmp_path / "team.png")
    page = (
        f'<svg {_SVG}><text id="title" x="60" y="80" font-size="30" fill="#000000">'
        "门店与团队</text>"
        '<g id="store"><image href="store.png" x="60" y="120" width="500" height="300"/>'
        "</g>"
        '<g id="team"><image href="team.png" x="660" y="120" width="500" height="300"/>'
        "</g></svg>"
    )

    out, _report = _compile(tmp_path, [("p1", page)], svg_dir=tmp_path)

    slide = Presentation(str(out)).slides[0]
    colours = {
        group.name: Image.open(io.BytesIO(group.shapes[0].image.blob)).getpixel((1, 1))
        for group in slide.shapes
        if group.name in ("store", "team")
    }
    assert colours == {"store": (255, 0, 0), "team": (0, 0, 255)}


def test_an_inline_formula_becomes_native_math_in_the_text_run(tmp_path: Path) -> None:
    # The emitter's formula path uses tools/_native_formula's compiler, not a copy of its own.
    page = (
        f'<svg {_SVG}><text id="title" x="60" y="80" font-size="30" fill="#000000">'
        'Area <tspan data-pptx-inline-formula="\\pi r^2">πr²</tspan></text></svg>'
    )

    out, report = _compile(tmp_path, [("p1", page)])

    assert report.ok, report.errors()
    slide_xml = Presentation(str(out)).slides[0].shapes[0]._element.xml
    assert "<m:oMath" in slide_xml
    assert "<m:sSup>" in slide_xml


_R = 80.0
_ROUND = 2 * math.pi * _R


def _shape(tmp_path: Path, drawing: str) -> Any:
    out, report = _compile(tmp_path, [("P01", f"<svg {_SVG}>{drawing}</svg>")])
    assert report.ok, report.errors()
    [shape] = Presentation(str(out)).slides[0].shapes
    return shape


@pytest.mark.parametrize("width", [30, 6], ids=["thick", "thin"])
@pytest.mark.parametrize(
    ("dash", "extra", "start", "centre"),
    [
        ((0.25, 0.75), "", 0, (300, 300)),
        ((0.25, 0.75), 'transform="rotate(90 300 300)"', 90, (300, 300)),
        ((0.25, 0.75), 'transform="rotate(90 400 300)"', 90, (400, 200)),
        ((0.25, 0.75), 'transform="rotate(180 300 300)"', 180, (300, 300)),
        ((0.25, 0.75), f'stroke-dashoffset="{_ROUND / 4}"', 270, (300, 300)),
        ((0.25, 2), f'stroke-dashoffset="{-_ROUND / 2}"', 180, (300, 300)),
    ],
)
def test_a_ring_segment_is_where_the_page_draws_it(  # Bug 272
    tmp_path: Path,
    dash: tuple[float, float],
    extra: str,
    start: int,
    centre: tuple[int, int],
    width: int,
) -> None:
    lengths = " ".join(f"{part * _ROUND}" for part in dash)
    shape = _shape(
        tmp_path,
        f'<circle cx="300" cy="300" r="{_R}" fill="none" stroke="#C00000" stroke-width="{width}"'
        f' stroke-dasharray="{lengths}" {extra}/>',
    )

    edges = (_R - width / 2, _R + width / 2)
    ends = [(r, math.radians(a)) for r in edges for a in (start, start + 90)]
    xs = [centre[0] + r * math.cos(a) for r, a in ends]
    ys = [centre[1] + r * math.sin(a) for r, a in ends]
    box = (shape.left, shape.top, shape.left + shape.width, shape.top + shape.height)
    assert [v / 9525 for v in box] == pytest.approx([min(xs), min(ys), max(xs), max(ys)], abs=0.1)


@pytest.mark.parametrize("width", [40, 6], ids=["thick", "thin"])
@pytest.mark.parametrize(
    ("around", "own", "points"),
    [
        # Where the quarter from three to six o'clock starts and ends, on the circle itself.
        ("scale(2)", "", [(360, 200), (200, 360)]),
        ("translate(50 20) scale(2)", "", [(410, 220), (250, 380)]),
        ("", "translate(30 40)", [(210, 140), (130, 220)]),
        ("", "translate(200 200) scale(-1 1)", [(20, 300), (100, 380)]),
        ("", "translate(5 6) rotate(90 100 100)", [(105, 186), (25, 106)]),
        ("scale(2)", "rotate(90 100 100)", [(200, 360), (40, 200)]),
        ("scale(3 1)", "", [(540, 100), (300, 180)]),
    ],
)
def test_a_ring_segment_takes_every_transform(
    tmp_path: Path, around: str, own: str, points: list[tuple[int, int]], width: int
) -> None:
    ring = (
        f'<circle cx="100" cy="100" r="{_R}" fill="none" stroke="#C00000" stroke-width="{width}"'
        f' stroke-dasharray="{_ROUND / 4} {_ROUND}"' + (f' transform="{own}"/>' if own else "/>")
    )
    group = f'<g transform="{around}">{ring}</g>' if around else ring
    out, report = _compile(tmp_path, [("P01", f"<svg {_SVG}>{group}</svg>")])
    assert report.ok, report.errors()
    [xfrm] = Presentation(str(out)).slides[0]._element.xpath(".//p:sp/p:spPr/a:xfrm")
    left, top = int(xfrm.off.get("x")), int(xfrm.off.get("y"))
    drawn = [
        ((left + int(p.get("x"))) / 9525, (top + int(p.get("y"))) / 9525)
        for p in xfrm.getparent().iter("{*}pt")
    ]

    # Without caps the outline is the outer edge and then the inner one, back to the start.
    outer, inner = drawn[: len(drawn) // 2], drawn[len(drawn) // 2 :][::-1]
    ends = [
        ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in ((outer[i], inner[i]) for i in (0, -1))
    ]
    assert ends == [pytest.approx(point, abs=0.1) for point in points]


@pytest.mark.parametrize("scale", ["scale(2)", "translate(9 9) scale(0.5)"])
def test_a_ring_whose_line_does_not_scale_keeps_its_line(tmp_path: Path, scale: str) -> None:
    factor = 2 if "2" in scale else 0.5
    ring = (
        f'<circle cx="100" cy="100" r="{_R}" fill="none" stroke="#C00000" stroke-width="6"'
        f' vector-effect="non-scaling-stroke" stroke-dasharray="{{}} {_ROUND * 2}"/>'
    )

    # The dash is as long on the slide as it says, so it is half a ring at either size.
    half = ring.format(_ROUND * factor / 2)
    out, report = _compile(
        tmp_path, [("P01", f'<svg {_SVG}><g transform="{scale}">{half}</g></svg>')]
    )

    assert report.ok, report.errors()
    [shape] = Presentation(str(out)).slides[0]._element.xpath(".//p:sp/p:spPr/a:xfrm/a:ext")
    assert int(shape.get("cx")) / 9525 == pytest.approx(2 * _R * factor + 6, abs=0.1)
    assert int(shape.get("cy")) / 9525 == pytest.approx(_R * factor + 3, abs=0.1)


@pytest.mark.parametrize("width", [30, 6], ids=["thick", "thin"])
@pytest.mark.parametrize(
    ("axis", "transform", "angle", "reds"),
    [
        # The lower half of a ring: down it the gradient starts in the middle, across it is whole.
        ('x1="0" y1="0" x2="0" y2="1"', "scale(1)", 90, (128, 0)),
        ('x1="0" y1="0" x2="1" y2="0"', "scale(1)", 0, (255, 0)),
        # Turned half a round, the segment is the upper half and the gradient runs upwards.
        ('x1="0" y1="0" x2="0" y2="1"', "rotate(180 300 300)", 270, (128, 0)),
        # Three times as wide, the bands of one colour lean the other way: atan(3), not atan(1/3).
        ('x1="0" y1="0" x2="1" y2="1"', "scale(3 1)", 71.565, (191, 0)),
    ],
)
def test_a_ring_segment_is_painted_as_a_part_of_its_circle(
    tmp_path: Path, axis: str, transform: str, angle: float, reds: tuple[int, int], width: int
) -> None:
    shape = _shape(
        tmp_path,
        f'<defs><linearGradient id="g" {axis}><stop offset="0" stop-color="#FF0000"/>'
        '<stop offset="1" stop-color="#0000FF"/></linearGradient></defs>'
        f'<circle cx="300" cy="300" r="{_R}" fill="none" stroke="url(#g)" stroke-width="{width}"'
        f' stroke-dasharray="{_ROUND / 2} {_ROUND}" transform="{transform}"/>',
    )

    [paint] = shape._element.xpath("./p:spPr/a:gradFill")
    stops = [int(colour.get("val")[:2], 16) for colour in paint.iter("{*}srgbClr")]
    # The corner of the frame lies half a line outside the circle, so a slanted axis starts earlier.
    outside = 255 * width / (8 * _R) if angle % 90 else 0
    assert (stops[0], stops[-1]) == pytest.approx((reds[0] + outside, reds[1]), abs=1)
    assert int(paint.find("{*}lin").get("ang")) == pytest.approx(angle * 60000, abs=60)


@pytest.mark.parametrize("width", [30, 6], ids=["thick", "thin"])
def test_a_ring_segment_keeps_its_name(tmp_path: Path, width: int) -> None:
    ring = (
        f'<circle cx="300" cy="300" r="{_R}" fill="none" stroke="#C00000" stroke-width="{width}"'
        f' stroke-dasharray="{_ROUND / 2} {_ROUND}"'
    )

    assert _shape(tmp_path, f'{ring} id="progress"/>').name == "progress"
    assert _shape(tmp_path, f"{ring}/>").name.startswith("Arc ")


def test_a_ring_segment_refuses_a_radial_gradient(tmp_path: Path) -> None:
    page = (
        f'<svg {_SVG}><defs><radialGradient id="g"><stop offset="0" stop-color="#FF0000"/>'
        '<stop offset="1" stop-color="#0000FF"/></radialGradient></defs>'
        f'<circle cx="300" cy="300" r="{_R}" fill="none" stroke="url(#g)" stroke-width="6"'
        f' stroke-dasharray="{_ROUND / 2} {_ROUND}"/></svg>'
    )

    _out, report = _compile(tmp_path, [("P01", page)])

    assert any("radial gradient cannot paint one segment" in e for e in report.errors())


@pytest.mark.parametrize(("cap", "reach"), [("butt", 0), ("round", 10), ("square", 10)])
def test_a_ring_segment_keeps_the_ends_of_its_line(tmp_path: Path, cap: str, reach: int) -> None:
    # The lower half of a ring: only its ends can reach above the middle, at y = 300.
    shape = _shape(
        tmp_path,
        f'<circle cx="300" cy="300" r="{_R}" fill="none" stroke="#C00000" stroke-width="20"'
        f' stroke-dasharray="{_ROUND / 2} {_ROUND}" stroke-linecap="{cap}"/>',
    )

    assert shape.top / 9525 == pytest.approx(300 - reach, abs=0.1)


@pytest.mark.parametrize(
    ("axis", "expected"),
    [
        ('x1="0" x2="1"', [(0, "000000"), (100000, "FFFFFF")]),
        ('x1="1" x2="0"', [(0, "000000"), (100000, "FFFFFF")]),
        ('x1="0" y1="0" x2="1" y2="1"', [(0, "000000"), (100000, "FFFFFF")]),
        ('x1="0.2" x2="0.6"', [(0, 0), (20000, 0), (60000, 255), (100000, 255)]),
        ('x1="0.6" x2="0.2"', [(0, 0), (40000, 0), (80000, 255), (100000, 255)]),
        ('x1="0" y1="0.2" x2="0" y2="0.6"', [(0, 0), (20000, 0), (60000, 255), (100000, 255)]),
        ('x1="-0.1" x2="1.1"', [(0, 21), (100000, 234)]),
        (
            'x1="0.25" y1="0.25" x2="0.75" y2="0.75"',
            [(0, 0), (25000, 0), (75000, 255), (100000, 255)],
        ),
    ],
)
def test_a_gradient_starts_and_ends_where_the_page_says(  # Bug 233
    tmp_path: Path, axis: str, expected: list[tuple[int, Any]]
) -> None:
    shape = _shape(
        tmp_path,
        f'<defs><linearGradient id="g" {axis}><stop offset="0" stop-color="#000000"/>'
        '<stop offset="1" stop-color="#FFFFFF"/></linearGradient></defs>'
        '<rect x="10" y="10" width="400" height="200" fill="url(#g)"/>',
    )

    stops = [
        (int(stop.get("pos")), stop[0].get("val"))
        for stop in shape._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}gs")
    ]
    assert stops == [
        (at, grey if isinstance(grey, str) else f"{grey:02X}" * 3) for at, grey in expected
    ]


@pytest.mark.parametrize(
    ("axis", "stops", "expected"),
    [
        ('x1="0" x2="0.5"', ((0, "000000"), (0, "FFFFFF"), (1, "FFFFFF")), {"FFFFFF"}),
        ('x1="0.5" x2="1"', ((0, "FFFFFF"), (1, "FFFFFF"), (1, "000000")), {"FFFFFF"}),
        ('x1="-0.1" x2="0.1"', ((0, "000000"), (0.5, "000000"), (0.5, "FFFFFF")), {"FFFFFF"}),
        ('x1="1" x2="1.1"', ((0, "FFFFFF"), (1, "000000")), {"FFFFFF"}),
        ('x1="-0.1" x2="0"', ((0, "FFFFFF"), (1, "000000")), {"000000"}),
        ('x1="1" x2="0.5"', ((0, "000000"), (0, "FFFFFF"), (1, "FFFFFF")), {"FFFFFF"}),
    ],
)
def test_a_colour_that_ends_at_the_edge_does_not_shade_the_shape(
    tmp_path: Path, axis: str, stops: tuple[tuple[float, str], ...], expected: set[str]
) -> None:
    marks = "".join(f'<stop offset="{at}" stop-color="#{colour}"/>' for at, colour in stops)
    shape = _shape(
        tmp_path,
        f'<defs><linearGradient id="g" {axis}>{marks}</linearGradient></defs>'
        '<rect x="10" y="10" width="400" height="200" fill="url(#g)"/>',
    )

    assert {c.get("val") for c in shape._element.iter("{*}srgbClr")} == expected


def _points(corners: list[tuple[int, int]]) -> str:
    return " ".join(f"{x},{y}" for x, y in corners)


_BOX = [(0, 0), (200, 0), (200, 100), (0, 100)]
_TIPS = [(100, 0), (200, 50), (100, 100), (0, 50)]
_PEAK = [(100, 0), (200, 100), (0, 100)]
_SIX = [(50, 0), (150, 0), (200, 50), (150, 100), (50, 100), (0, 50)]


@pytest.mark.parametrize("close", [False, True], ids=["open", "first corner repeated"])
@pytest.mark.parametrize(
    ("corners", "preset"),
    [
        (_BOX, "rect"),
        (_BOX[::-1], "rect"),
        (_TIPS[2:] + _TIPS[:2], "diamond"),
        (_PEAK, "triangle"),
        (_SIX, "hexagon"),
        ([_BOX[i] for i in (0, 2, 1, 3)], None),
        ([_TIPS[i] for i in (0, 2, 1, 3)], None),
        ([_SIX[i] for i in (0, 3, 1, 4, 2, 5)], None),
    ],
)
def test_only_an_outline_in_order_is_a_preset(  # Bug 217
    tmp_path: Path, corners: list[tuple[int, int]], preset: str | None, close: bool
) -> None:
    drawn = _points(corners + corners[:1] if close else corners)

    xml = _shape(tmp_path, f'<polygon points="{drawn}" fill="#C00000"/>')._element.xml

    assert ("<a:custGeom" in xml) is (preset is None)
    assert preset is None or f'prst="{preset}"' in xml


@pytest.mark.parametrize("tag", ["polyline", "path"])
@pytest.mark.parametrize(
    ("paint", "colour"),
    [('fill="#C00000"', "C00000"), ("", "000000"), ('fill="none"', None)],
)
@pytest.mark.parametrize("corners", [[(0, 0), (200, 0), (200, 100)], [(0, 0), (90, 99), (200, 9)]])
def test_an_open_line_keeps_the_fill_the_page_shows(  # Bug 228
    tmp_path: Path, corners: list[tuple[int, int]], paint: str, colour: str | None, tag: str
) -> None:
    drawn = (
        f'points="{_points(corners)}"'
        if tag == "polyline"
        else 'd="M' + " L".join(f"{x} {y}" for x, y in corners) + '"'
    )

    shape = _shape(tmp_path, f'<{tag} {drawn} {paint} stroke="#0000C0" stroke-width="4"/>')

    fill = shape._element.spPr.find("{*}solidFill")
    assert (None if fill is None else fill[0].get("val")) == colour


def test_a_straight_line_without_a_fill_attribute_is_still_a_line(tmp_path: Path) -> None:
    shape = _shape(tmp_path, '<polyline points="0,0 200,90" stroke="#0000C0" stroke-width="4"/>')

    assert 'prst="line"' in shape._element.xml and "<a:noFill/>" in shape._element.xml


def test_a_picture_in_a_page_keeps_its_description(tmp_path: Path) -> None:  # Bug 366
    Image.new("RGB", (40, 20), "#C00000").save(tmp_path / "red.png")
    box = 'href="red.png" x="10" y="{}" width="40" height="20"'
    page = (
        f'<svg {_SVG}><image {box.format(10)} aria-label="Gate &amp; &quot;dock&quot;"/>'
        f"<image {box.format(50)}><title>Second\n gate</title></image>"
        f"<image {box.format(90)}/></svg>"
    )

    out, report = _compile(tmp_path, [("P01", page)], resource_root=tmp_path)

    assert report.ok, report.errors()
    pictures = Presentation(str(out)).slides[0].shapes
    described = [s._element.nvPicPr.cNvPr.get("descr") for s in pictures]
    assert described == ['Gate & "dock"', "Second gate", None]
