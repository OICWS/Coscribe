"""Undo and redo for the edits the canvas's properties panel writes into an artboard's page, or into
a part several pages share.

The steps are kept per canvas, so an edit is undone from any of its artboards, and each names the
file it wrote (a page or a part, both in the canvas folder) and keeps that file's source from
before it. A step is taken back (or done again) only while every file the panel wrote is still
exactly what it last wrote: once coscribe (or anything else) has written one since, its work would
be lost, so the panel refuses and drops the steps. A new edit drops the steps there were to redo.

An edit's step is written before the edit (`intend_undo`), as pending with a hash of the source the
edit writes, and kept after it (`keep_for_undo`). If the app stops in between, the pending step
counts once its file holds exactly that source and is dropped otherwise: an edit is never left
without its undo, and neither an edit that never landed nor a later change by anything else is
taken back by it.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from .. import tools
from ..state_files import StateUnreadable, read_state
from .board_edits import BoardEditError, note_board_undo, remember_board_edit
from .design_canvas import canvas_of_page

logger = logging.getLogger(__name__)

_FOLDER = "design_undo"
_KEPT = 20

Step = dict[str, str]


class NothingToUndo(BoardEditError):
    """The canvas has no step from the panel to take back, or to do again."""


class PageWrittenSince(BoardEditError):
    """A file the panel wrote was written by something else after the panel's last step."""


def _record(page: Path, state_dir: Path) -> Path:
    owner = canvas_of_page(page) or page
    key = hashlib.sha1(os.path.normcase(str(owner.resolve())).encode("utf-8")).hexdigest()[:20]
    return state_dir / _FOLDER / f"{key}.json"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read(
    record: Path, folder: Path, *, pending: bool = True, changing: bool = False
) -> tuple[list[Step], list[Step], dict[str, str]]:
    """The steps to undo (each the source before it), to redo (each the source it undid), and a
    hash of what the panel last wrote into each file of `folder`. With `pending`, an edit whose
    step was written but not kept counts if its file holds exactly what the edit wrote."""
    kept = read_state(record, dict, changing=changing)
    if not isinstance(kept.get("now"), dict):
        return [], [], {}
    undo, redo, now = list(kept.get("undo") or []), list(kept.get("redo") or []), dict(kept["now"])
    step = kept.get("pending")
    if pending and isinstance(step, dict) and _holds(folder / str(step.get("file")), step):
        undo, now = _with_step(folder, undo, now, step["file"], step["source"], step["said"])
        now[step["file"]] = step["after"]
        redo = []
    return undo, redo, now


def _holds(file: Path, step: dict[str, str]) -> bool:
    try:
        return _digest(file.read_text(encoding="utf-8")) == step.get("after")
    except OSError:
        return False


def _with_step(
    folder: Path, undo: list[Step], now: dict[str, str], name: str, before: str, said: str
) -> tuple[list[Step], dict[str, str]]:
    """The steps once an edit of `name` from `before` is added: without the earlier ones when a
    file the panel wrote was changed by something else first."""
    others = {other: digest for other, digest in now.items() if other != name}
    unchanged = now.get(name, _digest(before)) == _digest(before)
    if not unchanged or (others and not _untouched(folder, others)):
        undo, now = [], {}
    return [*undo, {"file": name, "source": before, "said": said}], dict(now)


def _write(
    state_dir: Path,
    record: Path,
    undo: list[Step],
    redo: list[Step],
    now: dict[str, str],
    pending: dict[str, str] | None = None,
) -> None:
    if not undo and not redo and pending is None:
        record.unlink(missing_ok=True)
        return
    kept: dict[str, object] = {"undo": undo[-_KEPT:], "redo": redo[-_KEPT:], "now": now}
    if pending is not None:
        kept["pending"] = pending
    tools.document_files.write_state_json(record, kept, root=state_dir)


def _untouched(folder: Path, now: dict[str, str]) -> bool:
    for name, digest in now.items():
        try:
            if _digest((folder / name).read_text(encoding="utf-8")) != digest:
                return False
        except OSError:
            return False
    return bool(now)


def intend_undo(written: Path, before: str, after: str, said: str, state_dir: Path) -> None:
    """Called before an edit writes `after` into a page or part over `before`: its step, pending
    until `keep_for_undo` keeps it."""
    record = _record(written, state_dir)
    undo, redo, now = _read(record, written.parent, changing=True)
    step = {"file": written.name, "source": before, "said": said, "after": _digest(after)}
    _write(state_dir, record, undo, redo, now, step)


def commit_board_edit(written: Path, before: str, after: str, said: str, state_dir: Path) -> None:
    """Write an edit `plan_board_edit` planned, with its undo step and the note for coscribe. The
    step goes first, so a stop between the edit and its undo leaves neither alone."""
    intend_undo(written, before, after, said, state_dir)
    tools.document_files.publish_text(written, after)
    remember_board_edit(written, said, state_dir)
    keep_for_undo(written, before, said, state_dir)


def keep_for_undo(written: Path, before: str, said: str, state_dir: Path) -> None:
    """Called after an edit was written into a page or part: keep its source from before it."""
    record = _record(written, state_dir)
    # The pending step is this edit's own, which is added here once.
    try:
        undo, _, now = _read(record, written.parent, pending=False, changing=True)
    except StateUnreadable as error:
        logger.warning("A design edit can't be undone: %s", error)
        return  # The pending step stays, and counts while the file holds this edit.
    # The file was just written by this edit, so its last state is the source from before it.
    undo, now = _with_step(written.parent, undo, now, written.name, before, said)
    now[written.name] = _digest(written.read_text(encoding="utf-8"))
    _write(state_dir, record, undo, [], now)


def steps_left(
    page: Path, state_dir: Path, *, include_revision: bool = False
) -> dict[str, int | str]:
    """How many steps can be undone and redone on the page's canvas as it is now: none once
    something other than the panel has written one of the files it wrote."""
    undo, redo, now = _read(_record(page, state_dir), page.parent)
    if not _untouched(page.parent, now):
        undo, redo = [], []
    result: dict[str, int | str] = {"undo": len(undo), "redo": len(redo)}
    if include_revision:
        result["revision"] = history_revision(page, state_dir)
    return result


def history_revision(page: Path, state_dir: Path) -> str:
    record = _record(page, state_dir)
    return hashlib.sha256(record.read_bytes() if record.exists() else b"").hexdigest()


def _step(page: Path, state_dir: Path, *, redo: bool) -> dict[str, int]:
    record = _record(page, state_dir)
    undo_steps, redo_steps, now = _read(record, page.parent, changing=True)
    taking, giving = (redo_steps, undo_steps) if redo else (undo_steps, redo_steps)
    if not taking:
        raise NothingToUndo("There is no step from the panel to take on this canvas")
    if not _untouched(page.parent, now):
        _write(state_dir, record, [], [], {})
        raise PageWrittenSince("A page was written since the panel's last step")
    step = taking.pop()
    target = page.parent / step.get("file", page.name)
    if target.is_symlink() or target.parent != page.parent:
        raise PageWrittenSince("The page location changed")
    with tools.document_files.reserve_files(target):
        current = target.read_text(encoding="utf-8")
        if _digest(current) != now.get(target.name):
            raise PageWrittenSince("The page has changed")
        tools.document_files.publish_text(target, step["source"])
    giving.append({"file": target.name, "source": current, "said": step["said"]})
    now[target.name] = _digest(step["source"])
    _write(state_dir, record, undo_steps, redo_steps, now)
    note_board_undo(target, step["said"], state_dir, redone=redo)
    return {"undo": len(undo_steps), "redo": len(redo_steps)}


def undo_board_edit(page: Path, state_dir: Path) -> dict[str, int]:
    """Put back the file the panel's last edit on this canvas wrote; the steps left either way."""
    return _step(page, state_dir, redo=False)


def redo_board_edit(page: Path, state_dir: Path) -> dict[str, int]:
    """Do again the edit the panel last undid; the steps left either way."""
    return _step(page, state_dir, redo=True)
