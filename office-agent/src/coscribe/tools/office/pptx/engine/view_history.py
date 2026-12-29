"""Undo and redo in the Slides panel (design §9): the deck's pages put back as an earlier or later
build left them (`history`), and the deck built from them, under the deck's lock and refused
when the .pptx was changed outside coscribe, as every other change from the panel is."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from coscribe_pptx.section_format import SectionError

from ...._file_locks import file_lock
from ...._presentation_record import MANIFEST, read_manifest
from . import retained_png
from .build import DeckChangedError, _source_hash, build_deck, page_files
from .history import (
    HISTORY,
    actions,
    read_log,
    remember_archive,
    restore_archive,
    restore_state,
    set_position,
    state_digest,
)
from .panel_check import PanelCheck
from .panel_revision import revision
from .view import NotBuiltFromPages, pages_folder


class IncompleteHistory(SectionError):
    user_message = "This revision is incomplete or has changed. The current deck was kept."


def deck_history(deck: Path) -> dict[str, Any]:
    """What undo and redo would do now: who made the change each would take back or bring back
    ("coscribe" or "you"), None where there is none."""
    folder = _folder(deck)
    return actions(read_log(folder))


def _target(log: dict[str, Any], direction: int, discard: bool) -> int:
    states = log["states"]
    at: int = log["at"]
    if at < 0:
        raise ValueError("nothing to undo" if direction < 0 else "nothing to redo")
    if discard:
        target = at
        while target > 0 and states[target].get("by") == "you":
            target -= 1
        if states[target].get("by") not in ("coscribe", "powerpoint"):
            raise IncompleteHistory("no recorded Coscribe version")
        if target == at:
            raise ValueError("you have not changed anything since Coscribe's last version")
        return target
    if direction > 0 and "redo_through" in states[at]:
        for index in range(at + 1, len(states)):
            if states[index].get("by") != "you":
                break
            if states[index]["dir"] == states[at]["redo_through"]:
                return index
        raise IncompleteHistory("missing end of discarded edits")
    if not 0 <= at + direction < len(states):
        raise ValueError("nothing to undo" if direction < 0 else "nothing to redo")
    return at + direction


def _remember_for_redo(work: Path, deck: Path, pages: list[Path], log: dict[str, Any]) -> None:
    # An SVG edit captures the preceding archive. The final edit has no
    # successor to do that for it before a single undo or a full discard.
    current = log["states"][log["at"]]
    if (
        "zip_digest" not in current
        and "zip_times" not in current
        and not current.get("template")
        and all(page.suffix == ".svg" for page in pages)
        and current.get("digest") == state_digest(work, pages)
    ):
        remember_archive(work, deck)


def step_history(
    deck: Path,
    direction: int,
    *,
    resource_root: Path,
    discard: bool = False,
    version: str | None = None,
) -> dict[str, Any]:
    """Undo (`direction` -1) or redo (+1) one change, or with `discard` take back every change
    the user made since coscribe's last (a redo brings them back). Raises ValueError when there
    is none."""
    folder = _folder(deck)
    with file_lock(deck):
        if read_manifest(folder / MANIFEST).get("file"):
            from .file_revision import CurrentFile
            from .panel_revision import deck_version

            current = CurrentFile.open(deck, folder, resource_root)
            pages = page_files(folder, (".svg", ".html"))
            if version is None:
                version = deck_version(deck, folder, pages, read_log(folder))
            with revision(deck, folder, version, current=current) as (work, candidate):
                target = _target(read_log(work), direction, discard)
                current.restore(work, target, candidate, discard=discard)
            return {
                **deck_history(deck),
                "receipt": {
                    "requested": ["restore slide history"],
                    "allowed_consequences": [],
                    "collateral": [],
                    "unverified": [],
                },
            }
    with file_lock(deck), revision(deck, folder, version, template_pages=True) as (work, candidate):
        log = read_log(work)
        target = _target(log, direction, discard)
        pages = page_files(work, (".svg", ".html"))
        manifest = read_manifest(work / MANIFEST)
        entries = manifest["pages"]
        # Undo replaces all sources, including any edits that have yet to be built.
        if any(
            _source_hash(page.read_text(encoding="utf-8")) != entry["source"]
            for page, entry in zip(pages, entries, strict=True)
        ):
            raise DeckChangedError("Source edits have not been built")
        if discard or direction < 0:
            _remember_for_redo(work, deck, pages, log)
        state = log["states"][target]
        restore_state(work, folder / HISTORY / state["dir"], pages)
        restored = page_files(work, (".svg", ".html"))
        if state_digest(work, restored) != state.get("digest"):
            raise IncompleteHistory("incomplete history snapshot")
        check = PanelCheck.history(deck, manifest, restored, state)
        assets = retained_png.assets(
            check.original, manifest, restored, folder, resource_root, candidate.parent / "retained"
        )
        build_deck(
            work,
            candidate,
            panel_assets=assets,
            resource_root=resource_root if assets == folder else assets,
            recorded_as=None,
            before_save=check.capture,
        )
        receipt = check.verify(candidate)
        # Reinstating old ZIP timestamps can also change a chart workbook's bytes.
        # restore_archive independently requires the exact recorded archive digest.
        restore_archive(work, candidate, state)
        set_position(work, target, discard=discard)
    return {**deck_history(deck), "receipt": receipt}


def _folder(deck: Path) -> Path:
    folder = pages_folder(deck)
    if folder is None:
        raise NotBuiltFromPages(f"{deck.name} was not built from pages")
    return folder
