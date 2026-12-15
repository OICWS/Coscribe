"""A deck's files on disk: the .pptx and the pages folder whose build wrote it. The folder's
record names the deck relative to itself, so the two can move together (a renamed or synced
workspace); it is rewritten whenever the deck alone moves or is copied."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path
from typing import Any

from coscribe_pptx.manifest import (
    MANIFEST,
    package_digest,
    read_manifest,
    slide_hashes,
    write_manifest,
)
from pptx.exc import PackageNotFoundError

__all__ = [
    "MANIFEST",
    "copy_deck",
    "deck_files",
    "move_deck",
    "package_digest",
    "pages_folder",
    "read_manifest",
    "slide_hashes",
    "write_manifest",
]


def pages_folder(deck: Path) -> Path | None:
    """The folder next to `deck` whose build wrote it, whether or not it changed since. A deck
    renamed outside coscribe (in Explorer, by a script) is found again by its contents when a
    folder's recorded deck is gone and its last build wrote this entire package."""
    target = deck.resolve()
    orphans: list[tuple[Path, dict[str, Any]]] = []
    for folder in deck.parent.iterdir():
        manifest = read_manifest(folder / MANIFEST) if folder.is_dir() else {}
        if not manifest:
            continue
        if Path(manifest["deck"]) == target:
            return folder
        if not Path(manifest["deck"]).exists():
            orphans.append((folder, manifest))
    if not orphans or not deck.is_file():
        return None
    try:
        package = package_digest(deck)
        slides = slide_hashes(deck)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, PackageNotFoundError):
        return None
    matches = [
        f
        for f, m in orphans
        if m.get("package") == package and [e["slide"] for e in m["pages"]] == slides
    ]
    if len(matches) != 1:
        return None
    _point_record_at(matches[0], deck)
    return matches[0]


def deck_files(deck: Path) -> list[Path]:
    """The deck and, when a build of pages wrote it, that folder."""
    folder = pages_folder(deck)
    return [deck] if folder is None else [deck, folder]


def _point_record_at(folder: Path, deck: Path) -> None:
    write_manifest(folder, {**read_manifest(folder / MANIFEST), "deck": str(deck.resolve())})


def move_deck(deck: Path, target: Path) -> None:
    """Moves the deck, over `target` when it exists. Its pages folder follows it to another
    folder (only a folder beside the deck is looked at), and stays put for a rename."""
    folder = pages_folder(deck)
    replaced = pages_folder(target) if target.exists() else None
    deck.replace(target)
    # Two records naming one deck would let whichever folder is listed first answer for it.
    if replaced is not None and replaced != folder:
        (replaced / MANIFEST).unlink(missing_ok=True)
    if folder is None:
        return
    if folder.parent.resolve() != target.parent.resolve():
        moved = _free_name(target.parent / folder.name, target.stem)
        shutil.move(str(folder), str(moved))
        folder = moved
    _point_record_at(folder, target)


def _free_name(folder: Path, stem: str) -> Path:
    if not folder.exists():
        return folder
    twin = folder.with_name(f"{folder.name} ({stem})")
    n = 2
    while twin.exists():
        twin = folder.with_name(f"{folder.name} ({stem} {n})")
        n += 1
    return twin


def copy_deck(deck: Path, target: Path) -> None:
    """A second deck with its own copy of the pages folder, so editing one leaves the other."""
    folder = pages_folder(deck)
    shutil.copy2(deck, target)
    if folder is None:
        return
    twin = folder.with_name(f"{folder.name} ({target.stem})")
    n = 2
    while twin.exists():
        twin = folder.with_name(f"{folder.name} ({target.stem} {n})")
        n += 1
    shutil.copytree(folder, twin)
    _point_record_at(twin, target)
