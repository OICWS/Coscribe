"""What the Artifacts menu does to an artifact's file: rename it, copy it, move it to the
recycle bin. A deck is more than its .pptx, so these go through the files that belong to it."""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import tools
from ..tools import copy_deck, deck_files, doc_side_folder
from .dashboard import dashboard_folder, is_dashboard
from .design_canvas import CANVAS_SUFFIX, canvas_folder, is_canvas


class ArtifactFileError(Exception):
    """A refusal; `reason` is its text for the person, written here and never a system error's."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _is_deck(path: Path) -> bool:
    return path.suffix.lower() == ".pptx"


def _ending(path: Path) -> str:
    return path.name[-len(CANVAS_SUFFIX) :] if is_canvas(path) else path.suffix


def _side_folder_of(path: Path) -> Path | None:
    """Where the folder that belongs to `path` is or would be: a Doc's (versions, comments,
    pictures), a canvas's artboards, a dashboard's datasets."""
    if is_canvas(path):
        return canvas_folder(path)
    if path.suffix.lower() == ".md":
        return doc_side_folder(path)
    if path.suffix.lower() in (".html", ".htm"):
        return dashboard_folder(path)
    return None


def _side_folder(path: Path) -> Path | None:
    folder = _side_folder_of(path)
    if folder is None or not folder.is_dir():
        return None
    if path.suffix.lower() in (".html", ".htm"):
        with path.open("rb") as page:
            if not is_dashboard(page.read(8192)):
                return None
    return folder


def renamed_path(path: Path, name: str) -> Path:
    """Where `path` goes when it is named `name`: same folder and same ending."""
    ending = _ending(path)
    stem = name.strip()
    if stem.lower().endswith(ending.lower()):
        stem = stem[: -len(ending)].rstrip()
    if not stem or stem.startswith(".") or _FORBIDDEN.search(stem) or stem.endswith("."):
        raise ArtifactFileError("That name can't be used for a file")
    target = path.with_name(stem + ending)
    if target.exists() and not _same_file(target, path):
        raise ArtifactFileError(f"{target.name} already exists in that folder")
    folder, moved = _side_folder(path), _side_folder_of(target)
    if folder and moved is not None and moved.exists() and not _same_file(moved, folder):
        raise ArtifactFileError(f"{moved.name} already exists in that folder")
    return target


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


def rename_file(
    path: Path, name: str, on_move: Callable[[Path, Path], None] | None = None
) -> Path:
    target = renamed_path(path, name)
    folder, moved = _side_folder(path), _side_folder_of(target)
    sides = (folder, moved) if folder and moved else None
    tools.document_files.move_document(path, target, sides=sides, on_move=on_move)
    return target


def free_copy_path(path: Path) -> Path:
    """`name copy.ext`, then `name copy 2.ext`, the first that is free."""
    ending = _ending(path)
    stem = path.name[: -len(ending)] if ending else path.name

    def taken(candidate: Path) -> bool:
        folder = _side_folder_of(candidate)
        return (
            candidate.exists()
            or candidate.is_symlink()
            or (folder is not None and (folder.exists() or folder.is_symlink()))
        )

    candidate = path.with_name(f"{stem} copy{ending}")
    n = 2
    while taken(candidate):
        candidate = path.with_name(f"{stem} copy {n}{ending}")
        n += 1
    return candidate


def _companions(path: Path) -> list[Path]:
    if _is_deck(path):
        return deck_files(path)[1:]
    folder = _side_folder(path)
    return [folder] if folder else []


def _locks(folders: list[Path]) -> list[Path]:
    return [p for f in folders for p in (f, f / "comments.json", f / "versions")]


def copy_file(path: Path) -> Path:
    reserve = tools.document_files.reserve_files
    with reserve(path, path.parent):
        folders = _companions(path)
        folder = folders[0] if folders and not _is_deck(path) else None
        while True:
            target = free_copy_path(path)
            copied = _side_folder_of(target) if folder else None
            sides = [*folders, copied] if copied else folders
            with reserve(target, *_locks(sides)):
                try:
                    target.touch(exist_ok=False)
                except FileExistsError:
                    continue
                if copied is not None:
                    try:
                        copied.mkdir()
                    except FileExistsError:
                        target.unlink()
                        continue
                    except OSError:
                        target.unlink()
                        raise
                return _copy_claimed(path, target, folder, copied)


def _copy_claimed(path: Path, target: Path, folder: Path | None, copied: Path | None) -> Path:
    try:
        if _is_deck(path):
            copy_deck(path, target)
        else:
            shutil.copy2(path, target)
        if folder and copied:
            # A Doc's copy keeps its pictures and starts a fresh review history.
            ignore = (
                shutil.ignore_patterns("comments.json", "versions")
                if path.suffix.lower() == ".md"
                else None
            )
            shutil.copytree(folder, copied, ignore=ignore, dirs_exist_ok=True)
    except Exception:
        target.unlink(missing_ok=True)
        if copied:
            shutil.rmtree(copied)
        raise
    return target


def trash_file(path: Path) -> None:
    """The file and what belongs to it, to the recycle bin."""
    # Loaded on first use: only a delete needs it.
    from send2trash import send2trash

    reserve = tools.document_files.reserve_files
    with reserve(path, path.parent):
        folders = _companions(path)
        with reserve(*_locks(folders)):
            _trash_group([path, *folders], send2trash)


def _retry_readonly(remove: Callable[..., Any], name: str, error: Any) -> None:
    """Windows preserves read-only attributes on backup copies. Never chmod a link."""
    cause = error[1]
    path = Path(name)
    if (
        remove not in (os.unlink, os.remove, os.rmdir)
        or not isinstance(cause, PermissionError)
        or path.is_symlink()
        or getattr(path, "is_junction", lambda: False)()
    ):
        raise cause
    mode = path.stat().st_mode
    if mode & stat.S_IWRITE:
        raise cause
    path.chmod(mode | stat.S_IWRITE)
    remove(name)


def _trash_group(files: list[Path], send: Callable[[str], None]) -> None:
    # The OS recycles each item separately. Keep a private rollback copy until the
    # last call succeeds, since the bin does not offer a portable restore API.
    backup = Path(tempfile.mkdtemp(prefix=".coscribe-trash-", dir=files[0].parent))
    saved: dict[Path, Path] = {}
    try:
        for i, original in enumerate(files):
            copy = backup / str(i)
            if original.is_dir():
                shutil.copytree(original, copy, symlinks=True)
            else:
                shutil.copy2(original, copy, follow_symlinks=False)
            saved[original] = copy
        for original in files:
            send(str(original))
    except Exception:
        # Keep recovery material if the filesystem also refuses the rollback.
        for original, copy in saved.items():
            if not original.exists() and not original.is_symlink():
                copy.rename(original)
        shutil.rmtree(backup, onerror=_retry_readonly)
        raise
    shutil.rmtree(backup, onerror=_retry_readonly)
