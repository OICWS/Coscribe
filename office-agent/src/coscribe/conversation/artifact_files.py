"""What the Artifacts menu does to an artifact's file: rename it, copy it, move it to the
recycle bin. A deck is more than its .pptx, so these go through the files that belong to it."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from coscribe_dashboard import dashboard_folder, is_dashboard

from .. import tools
from ..tools import copy_deck, deck_files, doc_side_folder
from .design_canvas import CANVAS_SUFFIX, canvas_folder, is_canvas

_log = logging.getLogger(__name__)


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


def rename_file(path: Path, name: str, on_move: Callable[[Path, Path], None] | None = None) -> Path:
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


def copy_file(path: Path, register: Callable[[Path], None] | None = None) -> Path:
    """A copy beside the file, with what belongs to it. `register` puts it on record; when it
    can't, the copy goes too, so trying again never leaves a second one."""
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
                return _copy_claimed(path, target, folder, copied, register)


def _copy_claimed(
    path: Path,
    target: Path,
    folder: Path | None,
    copied: Path | None,
    register: Callable[[Path], None] | None,
) -> Path:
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
            if path.suffix.lower() == ".md":
                tools.document_files.rewrite_doc(target, copied, folder.name, copied.name)
    except Exception:
        target.unlink(missing_ok=True)
        if copied:
            shutil.rmtree(copied)
        raise
    if register is not None:
        try:
            register(target)
        except Exception:
            made = [f for f in _companions(target) if f not in _companions(path)]
            target.unlink(missing_ok=True)
            for made_folder in made:
                shutil.rmtree(made_folder, ignore_errors=True)
            raise
    return target


def trash_file(path: Path, *, expected_folder: Path | None = None) -> None:
    """The file and what belongs to it, to the recycle bin."""
    # Loaded on first use: only a delete needs it.
    from send2trash import send2trash

    reserve = tools.document_files.reserve_files
    with reserve(path, path.parent):
        folders = _companions(path)
        if expected_folder is not None and folders != [expected_folder]:
            raise OSError("The artifact folder changed")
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


_TRASH_PREFIX = ".coscribe-trash-"
_TRASH_GROUP = "group.json"


def _trash_group(files: list[Path], send: Callable[[str], None]) -> None:
    # The OS recycles each item separately. Keep a private rollback copy until the
    # last call succeeds, since the bin does not offer a portable restore API. The copy
    # names its members first, so a restart can put back a group a stop left half recycled
    # (`recover_trash`).
    backup = Path(tempfile.mkdtemp(prefix=_TRASH_PREFIX, dir=files[0].parent))
    members = [os.path.relpath(original, files[0].parent) for original in files]
    (backup / _TRASH_GROUP).write_text(json.dumps(members), encoding="utf-8")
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


def recover_trash(folder: Path) -> None:
    """Put back what a stop left half recycled in `folder`. Each member of a group that is gone
    returns from its copy, unless something newer now has its name; the original is then in the
    recycle bin. A member that is still there is left as it is."""
    backups = [b for b in folder.glob(_TRASH_PREFIX + "*") if b.is_dir() and not b.is_symlink()]
    if not backups:
        return
    # The same reservation as `trash_file`, so a delete still under way is never undone.
    with tools.document_files.reserve_files(folder):
        for backup in sorted(backups):
            targets = _trash_members(backup, folder)
            if targets is None:
                # Left by a stop before anything was sent, or by an older version: the files
                # are all still in place, and the copy is kept for a person to look at.
                _log.warning("Kept an unrecognized trash copy: %s", backup)
                continue
            missing = False
            for index, target in enumerate(targets):
                copy = backup / str(index)
                if target.exists() or target.is_symlink():
                    continue
                if copy.exists() or copy.is_symlink():
                    copy.rename(target)
                else:
                    missing = True
            if missing:
                _log.warning("Kept a partial trash copy: %s", backup)
            else:
                shutil.rmtree(backup, onerror=_retry_readonly)


def _trash_members(backup: Path, folder: Path) -> list[Path] | None:
    try:
        names = json.loads((backup / _TRASH_GROUP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        return None
    targets = [folder / name for name in names]
    # Every member sits beside the file it belongs to; anything else is not ours to write.
    if any(t.parent != folder or t.name in ("", ".", "..") for t in targets):
        return None
    return targets
