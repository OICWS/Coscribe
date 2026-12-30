"""Keep the PowerPoint and page revisions together, even when no page text changes."""

from pathlib import Path

import pytest
from coscribe_pptx import EditOperation, edit_deck, inspect_deck
from pptx import Presentation

from coscribe.tools._file_locks import file_lock
from coscribe.tools.office.pptx import DeckChangedError, SectionError, read_deck, step_history
from coscribe.tools.office.pptx.engine import history
from coscribe.tools.office.pptx.engine.panel_revision import deck_version, revision

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_local_slide_edit import _OTHER

# An excerpt from the model-authored Q3 review. Retain a named group,
# annotations and a picture, even if another application rewrites the slide.
_PAGE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
<text id="title" x="64" y="118" font-size="40">Alpha</text>
<g id="hero"><rect x="60" y="186" width="340" height="220" fill="#EFF6FF"/>
<text x="84" y="300" font-family="Cambria" font-size="86" fill="#B4342C">55.4%</text>
<text x="84" y="350" font-size="22" fill="#1E293B">Q3 目标达成率</text></g>
<desc id="notes">按季度比较</desc></svg>"""


def _file(root: Path) -> Path:
    deck = _deck(root, ("01.svg", _PAGE), ("02.svg", _PAGE), ("03.svg", _OTHER))
    prs = Presentation(deck)
    prs.slides[1].shapes.title.text = "POWERPOINT 2083"
    prs.slides[1].notes_slide.notes_text_frame.text = "Keep me"
    prs.save(deck)
    return deck


def _next_file(deck: Path, title: str) -> bytes:
    data = deck.read_bytes()
    info = inspect_deck(data)
    shape = Presentation(deck).slides[1].shapes.title
    operation = EditOperation(info.slides[1].id, "text", shape.shape_id, title)
    return edit_deck(data, info.revision, [operation]).data


def _version(deck: Path) -> str:
    folder = deck.parent / "pages"
    return deck_version(deck, folder, sorted(folder.glob("*.svg")), history.read_log(folder))


def _store(deck: Path, data: bytes, version: str | None) -> None:
    from coscribe.tools.office.pptx.engine.file_revision import CurrentFile

    folder = deck.parent / "pages"
    with file_lock(deck):
        current = CurrentFile.open(deck, folder, deck.parent)
        with revision(deck, folder, version, current=current) as (work, candidate):
            current.save(work, current.data, current.original, by="powerpoint")
            candidate.write_bytes(data)
            current.save(work, data, current.original, by="you")


def test_undo_stops_at_the_external_save() -> None:
    from coscribe.tools.office.pptx.engine.view_history import IncompleteHistory, _target

    states = [{"by": "coscribe"}, {"by": "powerpoint"}, {"by": "you", "dir": "3"}]
    assert history.actions({"states": states, "at": 1}) == {"undo": None, "redo": "you"}
    assert history.actions({"states": states, "at": 2}) == {"undo": "you", "redo": None}
    assert _target({"states": states, "at": 2}, -1, True) == 1
    states[0]["redo_through"] = "3"
    with pytest.raises(IncompleteHistory):
        _target({"states": states, "at": 0}, 1, False)


def test_same_pages_distinct_files_undo_redo_and_discard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(history, "_KEEP", 5)
    deck = _file(tmp_path)
    saved = deck.read_bytes()
    folder = tmp_path / "pages"
    first = history.read_log(folder)["states"][0]
    for n in range(6):
        _store(deck, _next_file(deck, f"Panel {n}"), _version(deck))
    final = deck.read_bytes()
    states = history.read_log(folder)["states"]
    assert [s["by"] for s in states] == ["coscribe", "powerpoint", "you", "you", "you"]
    assert states[0]["dir"] == first["dir"]
    step_history(deck, -1, resource_root=tmp_path)
    assert Presentation(deck).slides[1].shapes.title.text == "Panel 4"
    step_history(deck, -1, discard=True, resource_root=tmp_path)
    assert deck.read_bytes() == saved
    assert not read_deck(deck)["history"]["undo"]
    with pytest.raises(DeckChangedError):
        step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == saved
    step_history(deck, 1, resource_root=tmp_path)
    assert Presentation(deck).slides[1].shapes.title.text == "Panel 4"
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == final


@pytest.mark.parametrize("version", [None, "wrong"])
def test_snapshot_needs_the_actual_file_revision(tmp_path: Path, version: str | None) -> None:
    deck = _file(tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError):
        _store(deck, _next_file(deck, "Panel"), version)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("changed", ["pages.json", "office.bin", "01.svg", "another save"])
def test_changed_input_cannot_be_restored_as_a_verified_history_entry(
    tmp_path: Path, changed: str
) -> None:
    deck = _file(tmp_path)
    _store(deck, _next_file(deck, "Panel"), _version(deck))
    folder = tmp_path / "pages"
    log = history.read_log(folder)
    if changed == "another save":
        deck.write_bytes(_next_file(deck, "New PowerPoint title"))
    else:
        path = folder / history.HISTORY / log["states"][-2]["dir"] / changed
        path.write_bytes(path.read_bytes() + b" ")
    before = _snapshot(tmp_path)
    with pytest.raises((DeckChangedError, SectionError)):
        step_history(deck, -1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_keep_the_powerpoint_start_as_well_as_the_last_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(history, "_KEEP", 5)
    _file(tmp_path)
    folder = tmp_path / "pages"
    pages = sorted(folder.glob("*.svg"))
    for n in range(7):
        pages[0].write_text(_PAGE.replace("Alpha", f"Q3 {n}"), encoding="utf-8")
        history.record_state(folder, pages, "powerpoint" if not n else "you")
    states = history.read_log(folder)["states"]
    assert [state["by"] for state in states] == ["coscribe", "powerpoint", "you", "you", "you"]


@pytest.mark.parametrize("again", [False, True])
def test_a_panel_comment_is_not_another_powerpoint_save(tmp_path: Path, again: bool) -> None:
    from coscribe.tools.office.pptx.engine.view_comments import add_comment, read_comments

    deck = _file(tmp_path)
    external = deck.read_bytes()
    _store(deck, _next_file(deck, "Panel"), _version(deck))
    note = add_comment(
        deck,
        slide="02",
        x=0.27,
        y=0.48,
        element="Title",
        text="Check Q3",
        author="Review",
        sent=False,
    )
    if again:
        _store(deck, _next_file(deck, "Panel 2"), _version(deck))
    edited = deck.read_bytes()
    step_history(deck, -1, discard=True, resource_root=tmp_path)
    assert deck.read_bytes() == external
    assert read_comments(deck) == [note]
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == edited
    assert read_comments(deck) == [note]


def test_tampering_with_a_saved_comment_stops_an_undo(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.engine.view_comments import add_comment

    deck = _file(tmp_path)
    add_comment(
        deck,
        slide="02",
        x=0.2,
        y=0.4,
        element="Title",
        text="Check Q3",
        author="Review",
        sent=False,
    )
    _store(deck, _next_file(deck, "Panel"), _version(deck))
    folder = tmp_path / "pages"
    earlier = history.read_log(folder)["states"][-2]
    saved = folder / history.HISTORY / earlier["dir"] / history.COMMENTS
    saved.write_bytes(saved.read_bytes() + b" ")
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError):
        step_history(deck, -1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_new_powerpoint_save_supersedes_the_old_redo_branch(tmp_path: Path) -> None:
    deck = _file(tmp_path)
    _store(deck, _next_file(deck, "Panel A"), _version(deck))
    _store(deck, _next_file(deck, "Abandoned panel edit"), _version(deck))
    step_history(deck, -1, resource_root=tmp_path)
    stale = _version(deck)
    second = _next_file(deck, "PowerPoint B")
    deck.write_bytes(second)
    before = _snapshot(tmp_path)
    with pytest.raises(DeckChangedError):
        step_history(deck, 1, resource_root=tmp_path, version=stale)
    assert _snapshot(tmp_path) == before
    latest = _next_file(deck, "Panel B")
    _store(deck, latest, _version(deck))
    step_history(deck, -1, discard=True, resource_root=tmp_path)
    assert deck.read_bytes() == second
    assert read_deck(deck)["history"] == {"undo": None, "redo": "you"}
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == latest
    assert read_deck(deck)["history"]["redo"] is None


@pytest.mark.parametrize("change", ["unchanged", "words", "insert"])
def test_undo_a_replacement_restores_the_archived_deck(tmp_path: Path, change: str) -> None:
    from coscribe.tools.office.pptx.engine import build_deck

    deck = _file(tmp_path)
    external = deck.read_bytes()
    _store(deck, _next_file(deck, "Panel A"), _version(deck))
    edited = deck.read_bytes()
    pages = tmp_path / "pages"
    first = pages / "01.svg"
    old = first.read_bytes()
    extra = pages / "04.svg"
    if change == "insert":
        extra.write_bytes(old)
    if change == "words":
        first.write_bytes(old.replace(b"Alpha", b"Next generation"))
    new = first.read_bytes()
    assert build_deck(pages, deck, resource_root=tmp_path, replace_changes=True).ok
    generated = deck.read_bytes()
    assert generated != edited and read_deck(deck)["history"]["undo"] == "coscribe"
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == edited and first.read_bytes() == old and not extra.exists()
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == external
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == edited
    step_history(deck, 1, resource_root=tmp_path)
    assert deck.read_bytes() == generated and first.read_bytes() == new
    assert extra.exists() == (change == "insert")
    assert not read_deck(deck)["changed"]
