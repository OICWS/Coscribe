"""Edit only the current file's matching slide without ever authorising an overwrite."""

from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import (
    DeckChangedError,
    SectionError,
    read_deck,
    save_slide,
    slide_parts,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck, local_edit
from coscribe.tools.office.pptx.engine.build import matches_build

from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _change, _parts
from .test_powerpoint_history import _PAGE, _file


def _rewrite(deck: Path, key: str, data: bytes) -> None:
    parts = _parts(deck)
    parts[key] = data
    with ZipFile(deck, "w") as z:
        for name, blob in parts.items():
            z.writestr(name, blob)


def test_reopened_file_preserves_another_slide_and_reverses_exactly(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    original, before = deck.read_bytes(), _parts(deck)
    folder = tmp_path / "pages"
    page = folder / "01.svg"
    source = page.read_bytes()
    result = save_slide(deck, 0, **_change(deck))
    assert result["name"] == page.name
    assert not result["receipt"]["unverified"]
    assert not matches_build(deck, folder)
    assert b"Bravo" in page.read_bytes() and b"hero" in page.read_bytes()
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == ["ppt/slides/slide1.xml"]
    saved = deck.read_bytes()
    assert Presentation(deck).slides[1].shapes.title.text == "POWERPOINT 2083"
    assert "Bravo" in slide_parts(deck, 0, tmp_path, bind_objects=True)["source"]
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original and page.read_bytes() == source
    assert not read_deck(deck)["history"]["undo"]
    with pytest.raises((ValueError, DeckChangedError)):
        step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == saved
    step_history(deck, -1, discard=True, resource_root=tmp_path)
    assert deck.read_bytes() == original


def test_another_external_save_cannot_be_undone_or_rebuilt_away(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    save_slide(deck, 0, **_change(deck))
    version = read_deck(deck)["version"]
    prs = Presentation(deck)
    prs.slides[1].shapes.title.text = "NEWER"
    prs.save(deck)
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError):
        step_history(deck, -1, version=version, resource_root=tmp_path)
    with pytest.raises(DeckChangedError):
        build_deck(tmp_path / "pages", deck, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("changed", ["same", "source", "picture", "protected", "other"])
def test_no_fallback_to_full_build_or_to_an_old_file(tmp_path: Path, changed: str) -> None:
    deck = _file(tmp_path)
    edit = _change(deck)
    if changed == "same":
        prs = Presentation(deck)
        prs.slides[0].shapes.title.text = "External"
        prs.save(deck)
        edit = _change(deck)
    elif changed == "source":
        (tmp_path / "pages/02.svg").write_text(_PAGE + " ", encoding="utf-8")
        edit = _change(deck)
    elif changed == "picture":
        (tmp_path / "pages/assets/photo.png").write_bytes(b"unreadable")
    elif changed == "protected":
        _rewrite(deck, "_xmlsignatures/sig1.xml", b"<signature/>")
        edit = _change(deck)
    else:
        prs = Presentation(deck)
        prs.slides[1].shapes.title.text = "Newer"
        prs.save(deck)
    before = _snapshot(tmp_path)
    with pytest.raises((DeckChangedError, SectionError)):
        save_slide(deck, 0, **edit)
    assert _snapshot(tmp_path) == before


def test_an_unverified_page_cannot_be_published_as_verified(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

    deck = _file(tmp_path)
    edit = _change(deck)
    before = _snapshot(tmp_path)
    stage = local_edit.stage

    def uncertain(*args):
        report, receipt = stage(*args)
        receipt["unverified"].append("Visual fidelity after full-HD conversion")
        return report, receipt

    with (
        patch.object(local_edit, "stage", uncertain),
        pytest.raises(UnexpectedChange, match="not fully verified"),
    ):
        save_slide(deck, 0, **edit)
    assert _snapshot(tmp_path) == before


def test_external_replacement_during_projection_wins(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    edit = _change(deck)
    before = _snapshot(tmp_path)
    stage = local_edit.stage

    def swap(*args, **kwargs):
        result = stage(*args, **kwargs)
        prs = Presentation(deck)
        prs.slides[1].shapes.title.text = "External winner"
        prs.save(deck)
        return result

    with patch.object(local_edit, "stage", swap), pytest.raises(DeckChangedError):
        save_slide(deck, 0, **edit)
    assert Presentation(deck).slides[1].shapes.title.text == "External winner"
    before[Path(deck.name)] = deck.read_bytes()
    assert _snapshot(tmp_path) == before


def test_snapshot_corruption_refuses_exact_restore(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    save_slide(deck, 0, **_change(deck))
    first, _ = sorted((tmp_path / "pages/.history").glob("*/office.bin"))
    first.write_bytes(first.read_bytes() + b"not the recorded archive")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        step_history(deck, -1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_sequential_saves_cannot_lose_the_powerpoint_baseline(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    baseline = deck.read_bytes()
    for n in range(4):
        side = slide_parts(deck, 0, tmp_path, bind_objects=True)
        old = "Alpha" if n == 0 else f"Q{n}"
        save_slide(
            deck,
            0,
            source=side["source"].replace(f">{old}<", f">Q{n + 1}<"),
            version=side["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )
    current = deck.read_bytes()
    assert Presentation(deck).slides[0].shapes.title.text == "Q4"
    assert Presentation(deck).slides[1].shapes.title.text == "POWERPOINT 2083"
    step_history(deck, -1, discard=True, resource_root=tmp_path)
    assert deck.read_bytes() == baseline
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == current


def test_a_drawing_match_only_covers_a_verified_svg(tmp_path: Path) -> None:
    from coscribe_pptx.manifest import MANIFEST, read_manifest

    from coscribe.tools.office.pptx.engine import file_edit

    slide = Presentation(_file(tmp_path)).slides[0]
    entry = read_manifest(tmp_path / "pages" / MANIFEST)["pages"][0]
    legacy = {k: v for k, v in entry.items() if k != "drawing"}
    assert file_edit.matches(legacy, slide)
    assert not file_edit.matches({**entry, "assets": "incorrect"}, slide)
    assert not file_edit.matches({**entry, "drawing": "incorrect"}, slide)
    slide.notes_slide.notes_text_frame.text = "Updated in PowerPoint"
    assert file_edit.matches(entry, slide)
    assert not file_edit.matches(legacy, slide)
    assert not file_edit.matches({**entry, "page": "01.html"}, slide)
    slide.shapes.title.text = "PowerPoint title"
    assert not file_edit.matches(entry, slide)


def test_unsafe_page_blocks_save_even_when_build_hashes_match(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine import file_edit

    deck = _file(tmp_path)
    edit = _change(deck)
    original = _snapshot(tmp_path)
    compile_pages = file_edit.compile_sources

    def unsafe(*args, **kwargs):
        report = compile_pages(*args, **kwargs)
        report.pages[1].unsafe_to_publish = True
        return report

    with (
        patch.object(file_edit, "compile_sources", unsafe),
        pytest.raises(DeckChangedError, match="reproduce the recorded build"),
    ):
        save_slide(deck, 0, **edit)
    assert _snapshot(tmp_path) == original


def test_live_writer_cannot_touch_the_powerpoint_slide(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine import file_edit
    from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

    deck = _file(tmp_path)
    edit = _change(deck)
    original = _snapshot(tmp_path)
    write = file_edit.write_parts

    def extra_change(package, result, changes):
        other = "ppt/slides/slide2.xml"
        assert set(changes) == {"ppt/slides/slide1.xml"}
        # Even a parse-equivalent rewrite of the user's slide is out of scope.
        write(package, result, {**changes, other: package.read(other) + b" "})

    with (
        patch.object(file_edit, "write_parts", extra_change),
        pytest.raises(UnexpectedChange, match="Unexpected package change"),
    ):
        save_slide(deck, 0, **edit)
    assert _snapshot(tmp_path) == original


def test_schema_failure_on_the_live_slide_keeps_every_byte(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    change = _change(deck)
    original = _snapshot(tmp_path)

    def refuse(element, context, *, before):
        assert "Bravo" in "".join(element.itertext())
        assert "Alpha" in "".join(before().itertext())
        raise RuntimeError("Invalid Office projection")

    with patch("coscribe_ooxml.assert_ooxml_valid", side_effect=refuse):
        with pytest.raises(RuntimeError, match="Invalid Office projection"):
            save_slide(deck, 0, **change)
    assert _snapshot(tmp_path) == original


def test_matching_save_reports_the_exact_new_draft_and_any_layout_errors(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    first = slide_parts(deck, 0, tmp_path, bind_objects=True)
    saved = save_slide(deck, 0, **_change(deck))
    later = slide_parts(deck, 0, tmp_path, bind_objects=True)
    assert saved["draftFingerprint"] == later["draftFingerprint"] != first["draftFingerprint"]
    assert saved["draftPictures"] == later["draftPictures"]
    assert saved["version"] == later["version"]


def test_layout_warning_from_a_verified_page_reaches_the_card(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    stage = local_edit.stage

    def checked(*args):
        report, receipt = stage(*args)
        report.pages[0].errors.append("Text exceeds the box")
        return report, receipt

    with patch.object(local_edit, "stage", checked):
        saved = save_slide(deck, 0, **_change(deck))
    assert saved["problems"] == ["Text exceeds the box"]


def test_the_history_limit_keeps_the_office_and_coscribe_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine import history

    # Exercise the first eviction and the following saves without 50 full builds.
    monkeypatch.setattr(history, "_KEEP", 5)
    deck = _file(tmp_path)
    external = deck.read_bytes()
    original = history.read_log(tmp_path / "pages")["states"][0]
    title = "Alpha"
    for n in range(6):
        now = slide_parts(deck, 0, tmp_path, bind_objects=True)
        changed = f"Q3 {n:02d}"
        save_slide(
            deck,
            0,
            source=now["source"].replace(title, changed),
            version=now["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )
        title = changed
    final = deck.read_bytes()
    states = history.read_log(tmp_path / "pages")["states"]
    assert [s["by"] for s in states] == ["coscribe", "powerpoint", "you", "you", "you"]
    assert states[0]["dir"] == original["dir"]
    step_history(deck, -1, discard=True, resource_root=tmp_path)
    assert deck.read_bytes() == external
    assert not read_deck(deck, tmp_path)["history"]["undo"]
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == final


@pytest.mark.parametrize("which", ["Q3", "目标达成率"])
def test_format_at_a_space_after_powerpoint_keeps_each_character(
    tmp_path: Path, which: str
) -> None:
    import coscribe_ooxml

    from .test_slide_run_format import _save

    deck = _file(tmp_path)
    external = deck.read_bytes()
    parts = _parts(deck)
    saved = _save(deck, which, f"<b>{which}</b>")
    assert saved["name"] == "01.svg" and not saved["receipt"]["unverified"]
    slide = Presentation(deck).slides[0]
    coscribe_ooxml.assert_ooxml_valid(slide.element, "PowerPoint slide")
    label = next(s for s in slide.shapes if s.name == "hero").shapes[-1]
    assert label.text == "Q3 目标达成率"
    runs = label.text_frame.paragraphs[0].runs
    assert [r.text for r in runs if r.font.bold] == [which]
    assert [k for k, v in _parts(deck).items() if v != parts[k]] == ["ppt/slides/slide1.xml"]
    first = deck.read_bytes()
    assert _save(deck, "Alpha", "Bravo")["name"] == "01.svg"
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == first
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == external
