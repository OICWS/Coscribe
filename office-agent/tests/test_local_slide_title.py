"""One generated title changes without converting its SVG or republishing other parts."""

import json
import multiprocessing
import os
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from coscribe_pptx.section_format import UnsafeRebuild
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
from coscribe.tools.office.pptx.engine import build_deck, local_title
from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_package import _change as external_change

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


def test_a_local_title_save_keeps_the_fonts_the_next_edit_needs(tmp_path: Path) -> None:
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
    compile_page = local_title.compile_sources

    def unexpected_fill(texts, *args, **kwargs):
        name, svg = texts[0]
        return compile_page([(name, svg.replace("#ffaa00", "#0000ff"))], *args, **kwargs)

    with patch.object(local_title, "compile_sources", side_effect=unexpected_fill):
        with pytest.raises(UnexpectedChange, match="unexpected title"):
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
    compile_page = local_title.compile_sources

    def unsafe(*args, **kwargs):
        report = compile_page(*args, **kwargs)
        report.pages[0].unsafe_to_publish = True
        if flag:
            setattr(report.pages[0], flag, True)
        return report

    with patch.object(local_title, "compile_sources", side_effect=unsafe):
        with pytest.raises(UnsafeRebuild) as refused:
            save_slide(deck, 0, **_change(deck))
    assert (refused.value.reason, refused.value.slide) == (reason, 1)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("concurrent", [False, True])
def test_local_title_refuses_collateral_or_a_new_external_revision(
    tmp_path: Path, concurrent: bool
) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    before = _snapshot(tmp_path)
    write = local_title.write_parts

    def changed(package, result, changes):
        if concurrent:
            external_change(deck, "size")
            before[Path("deck.pptx")] = deck.read_bytes()
        else:
            changes["ppt/slides/slide2.xml"] = package.read("ppt/slides/slide2.xml") + b" "
        write(package, result, changes)

    with patch.object(local_title, "write_parts", side_effect=changed):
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
def test_title_whose_width_moves_its_left_edge_uses_full_save(tmp_path: Path, anchor: str) -> None:
    title = _TITLE.replace('x="80"', f'x="640" text-anchor="{anchor}"')
    deck = _deck(tmp_path, ("01.svg", title), ("02.svg", _OTHER))
    result = save_slide(deck, 0, **_change(deck))
    assert result["name"] == "01.html"
    assert "Bravo" in slide_parts(deck, 0, tmp_path)["source"]
    assert result["receipt"]["unverified"] == ["Visual fidelity of slide 1 after SVG conversion"]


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
