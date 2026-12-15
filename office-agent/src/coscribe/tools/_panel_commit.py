"""Bind the Slides panel's staged pages and revision history to their owning deck."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from coscribe_pptx.section_format import SectionError

from ._document_commit import GroupCommit
from ._file_locks import file_lock


def _panel_member(name: Path) -> bool:
    if name.is_absolute() or name.drive or ".." in name.parts or ":" in str(name):
        return False
    if len(name.parts) == 1:
        return name.name in ("build.json", "comments.json") or name.suffix.lower() in (
            ".html",
            ".svg",
        )
    return (
        len(name.parts) == 2
        and name.parts[0] == ".history"
        and (name.name == "states.json" or name.name.isdecimal())
    )


def panel_group(deck: Path, folder: Path, backup: Path) -> GroupCommit:
    def allowed(name: Path) -> bool:
        return _panel_member(name) and (name.name.isdecimal() or not (folder / name).is_dir())

    return GroupCommit(deck, folder, backup, allowed)


def recover_panel(deck: Path, folder: Path) -> None:
    with file_lock(deck), file_lock(folder / "comments.json"):
        for backup in folder.glob(".slide-backup-*"):
            token = backup.name.removeprefix(".slide-backup-")
            if not re.fullmatch(r"[a-z0-9_]{8}", token) or not any(
                (backup / name).exists() for name in ("intent.json", "retired.json")
            ):
                continue
            try:
                group = panel_group(deck, folder, backup)
                group.reconcile(inputs=(folder / "assets",))
                work = folder / f".slide-edit-{token}"
                if work.exists():
                    shutil.rmtree(work)
                group.retire()
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                raise SectionError(
                    f"Presentation recovery required. Keep the files in {backup}"
                ) from error
