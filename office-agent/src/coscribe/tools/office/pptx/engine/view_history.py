"""Undo and redo in the Slides panel (design §9): the deck's pages put back as an earlier or later
build left them (`history`), and the deck built from them, under the deck's lock and refused
when the .pptx was changed outside coscribe, as every other change from the panel is."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...._file_locks import file_lock
from ...._presentation_record import MANIFEST, read_manifest
from .build import DeckChangedError, _source_hash, build_deck, page_files
from .history import HISTORY, read_log, restore_state, set_position, state_digest
from .panel_revision import revision
from .section_format import SectionError
from .view import NotBuiltFromPages, pages_folder


class IncompleteHistory(SectionError):
    user_message = "This revision is incomplete or has changed. The current deck was kept."


def deck_history(deck: Path) -> dict[str, Any]:
    """What undo and redo would do now: who made the change each would take back or bring back
    ("coscribe" or "you"), None where there is none."""
    folder = _folder(deck)
    log = read_log(folder)
    states, at = log["states"], log["at"]
    return {
        "undo": states[at]["by"] if at > 0 else None,
        "redo": states[at + 1]["by"] if 0 <= at < len(states) - 1 else None,
    }


def step_history(
    deck: Path, direction: int, *, resource_root: Path, discard: bool = False
) -> dict[str, Any]:
    """Undo (`direction` -1) or redo (+1) one change, or with `discard` take back every change
    the user made since coscribe's last (a redo brings them back). Raises ValueError when there
    is none."""
    folder = _folder(deck)
    with file_lock(deck):
        log = read_log(folder)
        states = log["states"]
        if discard:
            target = log["at"]
            while target > 0 and states[target]["by"] == "you":
                target -= 1
            if log["at"] < 0 or target == log["at"]:
                raise ValueError("you have not changed anything since Coscribe's last version")
        else:
            target = log["at"] + direction
        if log["at"] < 0 or not 0 <= target < len(states):
            raise ValueError("nothing to undo" if direction < 0 else "nothing to redo")
        with revision(deck, folder) as (work, candidate):
            pages = page_files(work, (".svg", ".html"))
            entries = read_manifest(work / MANIFEST)["pages"]
            # Undo replaces all sources, including any edits that have yet to be built.
            if any(
                _source_hash(page.read_text(encoding="utf-8")) != entry["source"]
                for page, entry in zip(pages, entries, strict=True)
            ):
                raise DeckChangedError("Source edits have not been built")
            state = states[target]
            restore_state(work, folder / HISTORY / state["dir"], pages)
            restored = page_files(work, (".svg", ".html"))
            if state_digest(work, restored) != state.get("digest"):
                raise IncompleteHistory("incomplete history snapshot")
            build_deck(
                work, candidate, panel_assets=folder, resource_root=resource_root, recorded_as=None
            )
            set_position(work, target)
    return deck_history(deck)


def _folder(deck: Path) -> Path:
    folder = pages_folder(deck)
    if folder is None:
        raise NotBuiltFromPages(f"{deck.name} was not built from pages")
    return folder
