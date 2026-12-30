"""One generated title changes without converting its SVG or republishing other parts."""

import json
import multiprocessing
import os
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from coscribe_pptx.section_format import UnsafeRebuild
from lxml import etree
from PIL import Image
from pptx import Presentation

from coscribe.tools.office.pptx import (
    DeckChangedError,
    SectionError,
    SlideChanged,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck, local_edit
from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_package import _change as external_change
from .test_svg_to_section import _A, _P

_TITLE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<text id="title" x="80" y="200" font-size="44">Alpha</text>
<rect id="ring" x="90" y="310" width="100" height="70" fill="#ffaa00"/>
</svg>"""
_OTHER = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<image href="assets/photo.png" x="80" y="80" width="90" height="90"/></svg>"""


def _parts(deck: Path) -> dict[str, bytes]:
    with ZipFile(deck) as z:
        return {name: z.read(name) for name in z.namelist()}


def _change(deck: Path) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    return dict(
        source=slide["source"].replace("Alpha", "Bravo"),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


def _writes(*args) -> bool:
    """Whether this compile makes the file. The ones before it only plan the edit."""
    return args[0].name != "slide.pptx"


def test_one_svg_title_reopens_rebuilds_and_round_trips(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    before = _parts(deck)
    request = _change(deck)
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.svg"
    assert result["receipt"]["requested"] == ["text slide 1 object title"]
    assert not result["receipt"]["unverified"]
    assert "Bravo" in slide_parts(deck, 0, tmp_path, bind_objects=True)["source"]
    assert Presentation(deck).slides[0].shapes.title.text == "Bravo"
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    with pytest.raises(SlideChanged):
        save_slide(deck, 0, **request)
    step_history(deck, -1, resource_root=tmp_path)
    assert _parts(deck) == before
    step_history(deck, 1, resource_root=tmp_path)
    assert _parts(deck) == after
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


def test_a_local_edit_save_keeps_the_fonts_the_next_edit_needs(tmp_path: Path) -> None:
    title = _TITLE.replace('font-size="44"', 'font-size="44" font-family="Georgia"')
    deck = _deck(tmp_path, ("01.svg", title), ("02.svg", _OTHER))
    manifest = tmp_path / "pages" / "build.json"
    fonts = json.loads(manifest.read_text(encoding="utf-8"))["fonts"]
    theme = _parts(deck)["ppt/theme/theme1.xml"]
    assert b"Georgia" in theme
    save_slide(deck, 0, **_change(deck))
    assert json.loads(manifest.read_text(encoding="utf-8"))["fonts"] == fonts
    slide = slide_parts(deck, 0, tmp_path, bind_objects=True)
    moved = slide["source"].replace("left:135px", "left:180px")
    assert moved != slide["source"]
    save_slide(
        deck, 0, source=moved, version=slide["version"], resource_root=tmp_path, removed_ids=[]
    )
    assert _parts(deck)["ppt/theme/theme1.xml"] == theme


@pytest.mark.parametrize("damage", ["missing", "replacement", "target"])
def test_title_never_adopts_an_unverified_asset(tmp_path: Path, damage: str) -> None:
    title = _TITLE
    if damage == "target":
        title = title.replace(
            "</svg>", '<image href="assets/photo.png" x="400" y="80" width="90" height="90"/></svg>'
        )
    deck = _deck(tmp_path, ("01.svg", title), ("02.svg", _OTHER))
    photo = tmp_path / "pages/assets/photo.png"
    if damage == "missing":
        # A deck-wide digest alone cannot prove which slide owns the missing bytes.
        path = photo.parents[1] / "build.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["pages"][1].pop("picture_inputs")
        path.write_text(json.dumps(manifest), encoding="utf-8")
    request = _change(deck)
    if damage != "replacement":
        photo.unlink()
    else:
        Image.new("RGB", (96, 44), "red").save(photo)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before


def test_two_title_edits_undo_to_the_exact_first_revision(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    save_slide(deck, 0, **_change(deck))
    first = deck.read_bytes()
    request = _change(deck)
    request["source"] = request["source"].replace("Bravo", "Charlie")
    save_slide(deck, 0, **request)
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == first


def test_compiler_cannot_change_the_neighbouring_rectangle(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources

    def unexpected_fill(texts, *args, **kwargs):
        name, svg = texts[0]
        if _writes(*args):
            svg = svg.replace("#ffaa00", "#0000ff")
        return compile_page([(name, svg)], *args, **kwargs)

    with patch.object(local_edit, "compile_sources", side_effect=unexpected_fill):
        with pytest.raises(UnexpectedChange, match="unexpected changes"):
            save_slide(deck, 0, **_change(deck))
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize(
    ("flag", "reason"),
    [
        (None, "slide_render"),
        ("canvas_mismatch", "slide_canvas"),
        ("picture_error", "slide_picture"),
    ],
)
def test_a_title_that_cannot_be_drawn_names_its_slide(
    tmp_path: Path, flag: str | None, reason: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources

    def unsafe(*args, **kwargs):
        report = compile_page(*args, **kwargs)
        report.pages[0].unsafe_to_publish = True
        if flag:
            setattr(report.pages[0], flag, True)
        return report

    with patch.object(local_edit, "compile_sources", side_effect=unsafe):
        with pytest.raises(UnsafeRebuild) as refused:
            save_slide(deck, 0, **_change(deck))
    assert (refused.value.reason, refused.value.slide) == (reason, 1)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("concurrent", [False, True])
def test_local_edit_refuses_collateral_or_a_new_external_revision(
    tmp_path: Path, concurrent: bool
) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    write = local_edit.write_parts

    def changed(package, result, changes):
        if concurrent:
            external_change(deck, "size")
            before[Path("deck.pptx")] = deck.read_bytes()
        else:
            changes["ppt/slides/slide2.xml"] = package.read("ppt/slides/slide2.xml") + b" "
        write(package, result, changes)

    with patch.object(local_edit, "write_parts", side_effect=changed):
        with pytest.raises(DeckChangedError if concurrent else UnexpectedChange):
            save_slide(deck, 0, **_change(deck))
    assert _snapshot(tmp_path) == before


def _stop_during_publish(deck: Path) -> None:
    replace = os.replace

    def halt(src, dst):
        replace(src, dst)
        if Path(dst) == deck.parent / "pages/build.json":
            os._exit(73)

    with patch.object(os, "replace", halt):
        save_slide(deck, 0, **_change(deck))


def test_reopen_after_interruption_keeps_package_source_and_history_together(
    tmp_path: Path,
) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    writer = multiprocessing.get_context("spawn").Process(target=_stop_during_publish, args=(deck,))
    writer.start()
    writer.join(60)
    if writer.is_alive():
        writer.kill()
        writer.join()
    assert writer.exitcode == 73
    assert "Alpha" in slide_parts(deck, 0, tmp_path, bind_objects=True)["source"]
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("anchor", ["middle", "end"])
def test_title_whose_width_moves_its_left_edge_keeps_its_anchor(
    tmp_path: Path, anchor: str
) -> None:
    title = _TITLE.replace('x="80"', f'x="640" text-anchor="{anchor}"')
    deck = _deck(tmp_path, ("01.svg", title), ("02.svg", _OTHER))
    before = _parts(deck)
    first = Presentation(deck).slides[0].shapes.title
    result = save_slide(deck, 0, **_change(deck))
    assert result["name"] == "01.svg"
    assert "Bravo" in slide_parts(deck, 0, tmp_path)["source"]
    assert result["receipt"]["unverified"] == []
    saved = Presentation(deck).slides[0].shapes.title
    fraction = 0.5 if anchor == "middle" else 1
    assert saved.left + saved.width * fraction == pytest.approx(
        first.left + first.width * fraction, rel=0, abs=2
    )
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]


def test_title_language_change_uses_full_save(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    request = _change(deck)
    request["source"] = request["source"].replace("Bravo", "中文")
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.html"
    assert "中文" in slide_parts(deck, 0, tmp_path)["source"]
    assert Presentation(str(deck)).slides[0].shapes.title.text == "中文"


def test_title_promoted_to_bullet_uses_full_save(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    request = _change(deck)
    request["source"] = request["source"].replace("Bravo", "• Bravo")
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.html"
    assert "• Bravo" in slide_parts(deck, 0, tmp_path)["source"]
    assert "Bravo" in Presentation(str(deck)).slides[0].shapes.title.text


def test_mixed_script_title_changing_direction_uses_full_save(tmp_path: Path) -> None:
    title = _TITLE.replace("Alpha", "Alpha مرحبا")
    deck = _deck(tmp_path, ("01.svg", title), ("02.svg", _OTHER))
    request = _change(deck)
    request["source"] = request["source"].replace("Bravo مرحبا", "مرحبا Alpha")
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.html"
    assert "مرحبا Alpha" in slide_parts(deck, 0, tmp_path)["source"]
    assert Presentation(str(deck)).slides[0].shapes.title.text == "مرحبا Alpha"


def test_title_mixing_font_slots_uses_full_save(tmp_path: Path) -> None:
    title = _TITLE.replace('id="title"', 'id="title" font-family="Segoe UI, SimSun"').replace(
        "Alpha", "中文"
    )
    deck = _deck(tmp_path, ("01.svg", title), ("02.svg", _OTHER))
    request = _change(deck)
    request["source"] = request["source"].replace("中文", "中文 Alpha")
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.html"
    assert "中文 Alpha" in slide_parts(deck, 0, tmp_path)["source"]
    assert Presentation(str(deck)).slides[0].shapes.title.text == "中文 Alpha"


def test_title_run_becoming_bidi_uses_full_save_even_when_paragraph_stays_ltr(
    tmp_path: Path,
) -> None:
    title = _TITLE.replace("Alpha", "中文 Alpha")
    deck = _deck(tmp_path, ("01.svg", title), ("02.svg", _OTHER))
    request = _change(deck)
    request["source"] = request["source"].replace("中文 Bravo", "中文 مرحبا")
    result = save_slide(deck, 0, **request)
    assert result["name"] == "01.html"
    assert "中文 مرحبا" in slide_parts(deck, 0, tmp_path)["source"]
    assert Presentation(str(deck)).slides[0].shapes.title.text == "中文 مرحبا"


_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<desc id="notes">Say hello.</desc>
<text id="title" x="80" y="120" font-size="44">Alpha</text>
<rect id="ring" x="90" y="310" width="100" height="70" fill="#ffaa00"/>
<rect id="round" x="240" y="310" width="100" height="70" rx="12" fill="#ffaa00"/>
<circle id="dot" cx="430" cy="340" r="30" fill="#00aa00"/>
<ellipse x="0" id="oval" cx="600" cy="340" rx="40" ry="20" fill="#00aa00"/>
<line id="rule" x1="700" y1="300" x2="800" y2="300" stroke="#123456" stroke-width="3"/>
<line id="up" x1="700" y1="400" x2="800" y2="340" stroke="#123456" stroke-width="3"/>
<image id="photo" href="assets/photo.png" x="900" y="300" width="96" height="44"/>
<image id="cut" href="assets/photo.png" x="1050" y="300" width="60" height="60"
 preserveAspectRatio="xMidYMid slice"/>
<text id="body" x="80" y="450" font-size="20">Some <tspan font-weight="bold">bold</tspan>
 words</text>
<text id="lines" x="640" y="500" font-size="20" text-anchor="middle"><tspan x="640"
 dy="0">first</tspan><tspan x="640" dy="26">second</tspan></text>
<g id="card" transform="translate(100 550)"><rect id="panel" width="200" height="80"
 fill="#eeeeee"/><text id="label" x="10" y="40" font-size="20">in a card</text></g>
<path id="drawing" d="M700 500h80l20 40h-90z" fill="#0000ff"/>
</svg>""".replace('<ellipse x="0"', "<ellipse")
_BOX = ("left", "top", "width", "height")


def _drag(source: str, changes: dict[str, tuple[int, int, int, int]]) -> str:
    """What the card sends: all four edges of a dragged object as whole pixels."""
    root = etree.fromstring(source)
    for element in root:
        if element.get("id") not in changes:
            continue
        style = dict(part.split(":", 1) for part in element.attrib["style"].split(";"))
        for edge, by in zip(_BOX, changes[element.attrib["id"]], strict=True):
            style[edge] = f"{round(float(style[edge][:-2]) + by)}px"
        element.set("style", ";".join(":".join(pair) for pair in style.items()))
    return etree.tostring(root, encoding="unicode")


def _frames(deck: Path) -> dict[str, tuple[int, ...]]:
    # Lines have no name of their own, so each shape goes by its place in the drawing order.
    tree = ET.fromstring(_parts(deck)["ppt/slides/slide1.xml"])
    return {
        f"{number} {shape.find(f'./*/{_P}cNvPr').get('name')}": tuple(
            int(value)
            for tag in ("off", "ext")
            for value in shape.find(f"{_P}spPr/{_A}xfrm/{_A}{tag}").attrib.values()
        )
        for number, shape in enumerate(e for e in tree.iter() if e.tag in (_P + "sp", _P + "pic"))
    }


def _save_drag(deck: Path, changes: dict[str, tuple[int, int, int, int]]) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    return save_slide(
        deck,
        0,
        source=_drag(slide["source"], changes),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


_MOVES = {key: (21, -12, 0, 0) for key in ("title", "ring", "round", "dot", "oval", "rule", "up")}
_MOVES |= {key: (21, -12, 0, 0) for key in ("photo", "cut", "body", "lines", "panel", "label")}
_SIZES = {
    "ring": (0, 0, 30, 15),
    "round": (-30, 0, 30, 60),
    "dot": (0, 0, 30, 30),
    "oval": (0, 0, -30, 15),
    "rule": (0, 0, 60, 0),
    "up": (-15, 0, 15, 30),
    "photo": (0, 0, 72, 33),
    "cut": (0, 0, 60, 0),
    "panel": (0, 0, 30, 15),
}


@pytest.mark.parametrize(
    ("key", "change"), [*_MOVES.items(), *_SIZES.items(), ("dot", (0, 0, 60, 0))]
)
@pytest.mark.parametrize("named", [True, False])
def test_one_object_moves_or_grows_and_nothing_else_does(
    tmp_path: Path, key: str, change: tuple[int, int, int, int], named: bool
) -> None:
    page = _PAGE if named else _PAGE.replace(f' id="{key}"', "")
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", _OTHER))
    slide = slide_parts(deck, 0, tmp_path, bind_objects=True)
    if not named:
        ids = [e.get("id") for e in ET.fromstring(slide["source"])]
        key = next(i for i in ids if i.startswith("obj-"))
    before, frames = _parts(deck), _frames(deck)
    receipt = _save_drag(deck, {key: change})["receipt"]
    assert receipt["requested"] == [f"edit slide 1 object {key}"]
    assert not receipt["unverified"]
    after = _parts(deck)
    assert [name for name in before if before[name] != after[name]] == ["ppt/slides/slide1.xml"]
    assert before.keys() == after.keys()
    moved = [
        tuple(b - a for a, b in zip(old, new, strict=True))
        for old, new in zip(frames.values(), _frames(deck).values(), strict=True)
        if old != new
    ]
    # The card rounds to whole pixels.
    assert moved == [pytest.approx([edge * 6350 for edge in change], abs=3200)]
    # The page says the same as the slide, so the next build and undo find what they expect.
    step_history(deck, -1, resource_root=tmp_path)
    assert _parts(deck) == before
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


def test_a_move_beside_a_chart_a_shadow_and_an_arrow_keeps_them(tmp_path: Path) -> None:
    rich = _PAGE.replace(
        "</svg>",
        """<defs><linearGradient id="fade"><stop offset="0" stop-color="#112233"/><stop offset="1"
 stop-color="#445566"/></linearGradient><filter id="soft"><feDropShadow dx="0" dy="6"
 stdDeviation="8" flood-color="#000000" flood-opacity="0.1"/></filter><marker id="arrow"
 markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8 Z"
 fill="#64748B"/></marker></defs>
<rect id="shade" x="20" y="180" width="80" height="50" fill="url(#fade)" filter="url(#soft)"/>
<line id="arrowed" x1="120" y1="200" x2="200" y2="200" stroke="#64748B" stroke-width="3"
 marker-end="url(#arrow)"/>
<g id="chart" data-pptx-replace-with="chart"><metadata type="application/json">{"x": 900,
 "y": 450, "width": 300, "height": 200, "type": "column", "categories": ["A", "B"],
 "series": [{"name": "Q3", "values": [3, 5]}]}</metadata></g></svg>""",
    )
    deck = _deck(tmp_path, ("01.svg", rich), ("02.svg", _OTHER))
    before = _parts(deck)
    assert any(name.startswith("ppt/charts/") for name in before)
    assert _save_drag(deck, {"label": (15, 15, 0, 0)})["name"] == "01.svg"
    after = _parts(deck)
    assert [name for name in before if before[name] != after[name]] == ["ppt/slides/slide1.xml"]


@pytest.mark.parametrize("wrap", ["{}", '<g id="outer">{}</g>'])
def test_a_title_written_inside_a_group_moves_in_its_slide(tmp_path: Path, wrap: str) -> None:
    # The slide keeps the title outside the group, whose frame is still measured with it.
    group = wrap.format(
        '<g id="header"><rect id="bar" x="40" y="70" width="6" height="90" fill="#ffaa00"/>'
        '<text id="title" x="80" y="120" font-size="44">Alpha</text></g>'
    )
    page = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">{group}</svg>'
    deck = _deck(tmp_path, ("01.svg", page), ("02.svg", _OTHER))
    before, frames = _parts(deck), _frames(deck)
    result = _save_drag(deck, {"title": (160, 100, 0, 0)})
    assert result["name"] == "01.svg"
    assert not result["receipt"]["unverified"]
    after = _parts(deck)
    assert [name for name in before if before[name] != after[name]] == ["ppt/slides/slide1.xml"]
    bar = next(name for name in frames if name.endswith(" bar"))
    assert _frames(deck)[bar] == frames[bar]
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


def test_the_members_of_a_card_move_together(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    old = _frames(deck)
    result = _save_drag(deck, {"panel": (60, 30, 0, 0), "label": (60, 30, 0, 0)})
    assert result["name"] == "01.svg"
    moved = {name.split()[1] for name, frame in _frames(deck).items() if frame != old[name]}
    assert moved == {"panel", "label"}
    group = next(s for s in Presentation(str(deck)).slides[0].shapes if s.name == "card")
    assert (group.left, group.top) == (group.shapes[0].left, group.shapes[0].top)


@pytest.mark.parametrize(
    ("key", "change"),
    [
        ("body", (0, 0, 60, 0)),  # A text of the page has no width of its own.
        ("drawing", (30, 0, 0, 0)),
    ],
)
def test_a_frame_the_page_cannot_say_uses_the_full_save(
    tmp_path: Path, key: str, change: tuple[int, int, int, int]
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    result = _save_drag(deck, {key: change})
    assert result["name"] == "01.html"
    assert result["receipt"]["unverified"] == ["Visual fidelity of slide 1 after SVG conversion"]


def test_a_move_with_another_change_uses_the_full_save(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    slide = slide_parts(deck, 0, tmp_path, bind_objects=True)
    source = _drag(slide["source"], {"ring": (30, 0, 0, 0)}).replace("4.5px", "6px")
    result = save_slide(
        deck, 0, source=source, version=slide["version"], resource_root=tmp_path, removed_ids=[]
    )
    assert result["name"] == "01.html"


@pytest.mark.parametrize("planned", [True, False])
@pytest.mark.parametrize("wrong", ["neighbour", "distance", "fill"])
def test_a_move_the_compiler_draws_otherwise_is_never_written(
    tmp_path: Path, wrong: str, planned: bool
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources

    def changed(texts, *args, **kwargs):
        name, svg = texts[0]
        if 'x="110"' in svg and (planned or _writes(*args)):
            swap = {
                "neighbour": ('cx="430"', 'cx="431"'),
                "distance": ('x="110"', 'x="111"'),
                "fill": ('id="ring" x="110" y="310" width="100" height="70" fill="#ffaa00"',) * 2,
            }[wrong]
            old, new = swap
            svg = svg.replace(old, new.replace("#ffaa00", "#ff0000"))
        return compile_page([(name, svg)], *args, **kwargs)

    with patch.object(local_edit, "compile_sources", side_effect=changed):
        if planned:
            # Known before anything is written, so the full build saves the edit instead.
            assert _save_drag(deck, {"ring": (30, 0, 0, 0)})["name"] == "01.html"
            return
        with pytest.raises(UnexpectedChange):
            _save_drag(deck, {"ring": (30, 0, 0, 0)})
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("damage", ["missing", "replaced"])
def test_a_move_never_adopts_another_picture(tmp_path: Path, damage: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    photo = tmp_path / "pages/assets/photo.png"
    if damage == "missing":
        photo.unlink()
    else:
        Image.new("RGB", (96, 44), "red").save(photo)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        _save_drag(deck, {"ring": (30, 0, 0, 0)})
    assert _snapshot(tmp_path) == before


def test_two_moves_in_a_row_and_a_title_after_them(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    frames = _frames(deck)
    _save_drag(deck, {"up": (15, 0, 0, 0)})
    _save_drag(deck, {"up": (-15, 0, 0, 0)})
    assert _frames(deck) == frames
    assert save_slide(deck, 0, **_change(deck))["name"] == "01.svg"


def _look(deck: Path) -> list[str]:
    tree = ET.fromstring(_parts(deck)["ppt/slides/slide1.xml"])
    return ["".join(t.text or "" for t in p.iter(f"{_A}t")) for p in tree.iter(f"{_A}p")]


def _edit_objects(deck: Path, change) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    root = etree.fromstring(slide["source"])
    change({e.get("id"): e for e in root})
    return save_slide(
        deck,
        0,
        source=etree.tostring(root, encoding="unicode"),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


def _paint(element, name: str, colour: str) -> None:
    style = dict(part.split(":", 1) for part in element.get("style").split(";"))
    style[name] = colour
    element.set("style", ";".join(":".join(pair) for pair in style.items()))


def _say(element, old: str, new: str) -> None:
    for node in element.iter():
        node.text = node.text and node.text.replace(old, new)
        node.tail = node.tail and node.tail.replace(old, new)


_LOOKS = {
    "body words": (lambda e: _say(e["body"], "words", "terms"), "words", "terms"),
    "bold words": (lambda e: _say(e["body"], "bold", "strong"), "bold", "strong"),
    "second line": (lambda e: _say(e["left"], "later", "third"), "later", "third"),
    "member words": (lambda e: _say(e["label"], "card", "box"), "card", "box"),
    "text colour": (lambda e: _paint(e["body"], "color", "#0A7"), "000000", "00AA77"),
    "colour of two lines": (lambda e: _paint(e["left"], "color", "#112233"), "000000", "112233"),
    "member colour": (lambda e: _paint(e["label"], "color", "#112233"), "000000", "112233"),
    "fill": (lambda e: _paint(e["ring"], "background", "#0000ff"), "FFAA00", "0000FF"),
    "member fill": (lambda e: _paint(e["panel"], "background", "#0000ff"), "EEEEEE", "0000FF"),
}
_LEFT = """<text id="left" x="80" y="500" font-size="20"><tspan x="80" dy="0">first</tspan><tspan
 x="80" dy="26">later</tspan></text></svg>"""


@pytest.mark.parametrize("name", _LOOKS)
def test_words_and_colours_change_in_the_page_itself(tmp_path: Path, name: str) -> None:
    change, old, new = _LOOKS[name]
    deck = _deck(tmp_path, ("01.svg", _PAGE.replace("</svg>", _LEFT)), ("02.svg", _OTHER))
    before, said, frames = _parts(deck), _look(deck), _frames(deck)
    result = _edit_objects(deck, change)
    assert result["name"] == "01.svg" and not result["receipt"]["unverified"]
    after = _parts(deck)
    assert [part for part in before if before[part] != after[part]] == ["ppt/slides/slide1.xml"]
    slide = after["ppt/slides/slide1.xml"].decode()
    if "words" in name or name == "second line":
        assert _look(deck) == [text.replace(old, new) for text in said]
    else:
        assert _look(deck) == said and _frames(deck) == frames
        original = before["ppt/slides/slide1.xml"].decode()
        assert slide.count(new) > original.count(new) and slide.count(old) < original.count(old)
        assert len(slide) == len(original)
    step_history(deck, -1, resource_root=tmp_path)
    assert _parts(deck) == before
    step_history(deck, 1, resource_root=tmp_path)
    assert build_deck(tmp_path / "pages", deck, resource_root=tmp_path).ok
    assert _parts(deck) == after


def test_one_save_moves_paints_and_rewords(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))

    def change(objects) -> None:
        _say(objects["label"], "card", "blue box")
        _paint(objects["label"], "color", "#ffffff")
        _paint(objects["label"], "left", "200px")
        _paint(objects["panel"], "background", "#0000ff")

    assert _edit_objects(deck, change)["name"] == "01.svg"
    label = next(s for s in Presentation(str(deck)).slides[0].shapes if s.name == "card").shapes[1]
    assert label.text_frame.text == "in a blue box"
    assert str(label.text_frame.paragraphs[0].runs[0].font.color.rgb) == "FFFFFF"


_MIXED = "Visual fidelity of slide 1 after SVG conversion for text with mixed formats"


@pytest.mark.parametrize(
    ("change", "limit"),
    [
        (lambda e: _say(e["body"], "words", "中文"), _MIXED),
        (lambda e: _say(e["body"], "Some", "- Some"), _MIXED),
        (lambda e: e["label"].append(etree.fromstring("<b>new</b>")), _MIXED),
        (lambda e: _say(e["title"], "Alpha", "مرحبا"), _MIXED.split(" for ")[0]),
        # A size the emitter cannot reproduce falls back with the existing warning.
        (lambda e: _paint(e["title"], "font-size", "80.05px"), _MIXED.split(" for ")[0]),
    ],
)
def test_words_that_need_another_format_say_why_the_page_was_converted(
    tmp_path: Path, change, limit: str
) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    result = _edit_objects(deck, change)
    assert result["name"] == "01.html"
    assert result["receipt"]["unverified"] == [limit]


@pytest.mark.parametrize("wrong", ["words", "colour"])
def test_a_look_the_compiler_writes_otherwise_is_refused(tmp_path: Path, wrong: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    compile_page = local_edit.compile_sources
    old, new = ("terms", "tests") if wrong == "words" else ("#0a0b0c", "#0a0b0d")

    def changed(texts, *args, **kwargs):
        name, svg = texts[0]
        if _writes(*args):
            svg = svg.replace(old, new)
        return compile_page([(name, svg)], *args, **kwargs)

    paint = lambda e: _paint(e["ring"], "background", old)  # noqa: E731
    change = _LOOKS["body words"][0] if wrong == "words" else paint
    with patch.object(local_edit, "compile_sources", side_effect=changed):
        with pytest.raises(UnexpectedChange):
            _edit_objects(deck, change)
    assert _snapshot(tmp_path) == before


def test_a_representable_size_stays_in_the_svg_with_a_picture(tmp_path: Path) -> None:
    deck = _deck(tmp_path, ("01.svg", _PAGE), ("02.svg", _OTHER))
    before = _parts(deck)
    result = _edit_objects(deck, lambda e: _paint(e["title"], "font-size", "80px"))
    assert result["name"] == "01.svg"
    assert result["receipt"]["unverified"] == []
    title = Presentation(deck).slides[0].shapes.title
    assert title.text_frame.paragraphs[0].runs[0].font.size.pt == 40
    after = _parts(deck)
    assert after.keys() == before.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
