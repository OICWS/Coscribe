"""Move one document as a group. Keep originals on their own volumes until confirmation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from coscribe_dashboard import dashboard_folder, is_dashboard

from ._doc_marker import is_doc
from ._document_commit import copy_whole
from ._document_commit import publish_file as publish_file
from ._document_commit import publish_new as publish_new
from ._document_commit import reserve_files as reserve_files
from ._file_locks import file_lock, write_atomically
from ._move_doc import rewrite_doc as rewrite_doc
from ._presentation_record import MANIFEST, _free_name, pages_folder, read_manifest, write_manifest
from ._thumbnail import check_page_inputs as check_page_inputs
from ._thumbnail import check_preview as check_preview
from ._thumbnail import preview_bytes as preview_bytes
from ._workspace import WorkspaceScope

OnMove = Callable[[Path, Path], None]
_CHANGED = "The document changed during the move. Refresh the file and try again."


def _snapshot(path: Path) -> dict[str, bytes | None] | None:
    """Compare copies by content including empty directories, without following a saved link."""
    if path.is_symlink():
        raise OSError("Cannot move a linked companion")
    if not path.exists():
        return None
    entries: dict[str, bytes | None] = {}

    def visit(item: Path) -> None:
        key = str(item.relative_to(path))
        if item.is_symlink() or getattr(item, "is_junction", lambda: False)():
            raise OSError("Cannot move a linked companion")
        if item.is_dir():
            entries[key] = None
            for child in item.iterdir():
                visit(child)
        else:
            with item.open("rb") as stream:
                entries[key] = hashlib.file_digest(stream, "sha256").digest()

    visit(path)
    return entries


def _discard(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _retire(
    path: Path, rollback: ExitStack, backups: list[Path], saved: Path | None = None
) -> None:
    if path.exists():
        backup = path.replace(saved or path.with_name(f".coscribe-{uuid4().hex}.bak"))
        rollback.callback(backup.replace, path)
        backups.append(backup)


def _publish(
    staged: dict[Path, Path | None],
    retire: list[Path],
    confirm: Callable[[], None],
    saved: dict[Path, Path] | None = None,
) -> None:
    backups: list[Path] = []
    with ExitStack() as rollback:
        for path, candidate in staged.items():
            _retire(path, rollback, backups)
            if candidate is not None:
                expected = _snapshot(candidate)
                rollback.callback(_discard, path)
                shutil.move(str(candidate), str(path))
                if _snapshot(path) != expected:
                    raise OSError("Could not verify the moved file")
        for path in retire:
            _retire(path, rollback, backups, saved.get(path) if saved else None)
        confirm()
        rollback.pop_all()
    for backup in backups:
        _discard(backup)


def _sides(source: Path, target: Path) -> tuple[Path, Path] | None:
    if source.with_suffix(".doc").is_dir() and _is_doc_file(source):
        return source.with_suffix(".doc"), target.with_suffix(".doc")
    if source.suffix.lower() in (".html", ".htm") and dashboard_folder(source).is_dir():
        with source.open("rb") as stream:
            if is_dashboard(stream.read(8192)):
                return dashboard_folder(source), dashboard_folder(target)
    if source.name.lower().endswith(".design.json") and source.with_suffix("").is_dir():
        return source.with_suffix(""), target.with_suffix("")
    return None


def _replaced_sides(
    source: Path, target: Path, sides: tuple[Path, Path] | None
) -> Path | None:
    """The folder a replaced document leaves behind: its pictures, comments and history describe
    the old content, so the document that takes its name must not inherit them. Refuses to take
    or remove anything but that folder: replacing a document allows nothing else to go."""
    if _same_file(source, target):
        return None
    replaced = _sides(target, target) if target.is_file() else None
    own = replaced[0] if replaced and not _shared(target, source) else None
    old, new = sides or (None, None)
    if new is None and target.suffix.lower() == ".md" and _is_doc_file(source):
        # Another Doc's comments and history would show as this one's.
        orphan = target.with_suffix(".doc")
        new = orphan if orphan.is_dir() else None
    if new and new not in (old, own) and new.exists():
        raise FileExistsError(f"Destination already exists: {new.name}")
    mine = sides or _sides(source, target)
    kept = [source, *(mine[:1] if mine else ())]
    for folder in {new, own} - {old, None}:
        if folder and any(_inside(path, folder) for path in kept):
            raise ValueError(f"{source.name} is in the folder of the document it would replace")
    if any(_inside(target, folder) for folder in sides or ()):
        raise ValueError(f"{target.name} would be in the document's own folder")
    return None if own in (sides or ()) else own


def _shared(document: Path, other: Path) -> bool:
    """Whether a third document uses this one's folder too: a `.html` and a `.htm` report of one
    name have the same one, and it must stay for the document that stays."""
    own = _sides(document, document)
    return own is not None and any(
        _sides(path, path) == own
        for path in document.parent.iterdir()
        if path.stem.casefold() == document.stem.casefold()
        and path not in (document, other)
        and path.is_file()
    )


def _inside(path: Path, folder: Path) -> bool:
    return path.resolve().is_relative_to(folder.resolve())


def _same_file(source: Path, target: Path) -> bool:
    """One file under two spellings too (letter case on Windows, a link): it replaces nothing."""
    return target.exists() and source.samefile(target)


def copy_document(
    source: Path, target: Path, known: bytes | None, scope: WorkspaceScope | None = None
) -> tuple[str, str]:
    """Copy one file, a Doc with its pictures and without its comments and history. Returns the
    SHA-256 of what was read and of what was written: a Doc's copy names its own pictures."""
    both = source.suffix.lower() == target.suffix.lower() == ".md"
    both = both and not _same_file(source, target)
    sides = _sides(source, target) if both else None
    left = _replaced_sides(source, target, sides)
    if sides is None and left is None:
        digest = copy_whole(source, target, known)
        return digest, digest
    folders = {p for p in (*(sides or ()), left) if p}
    paths = {source, target, *folders}
    locks = [p / name for p in folders for name in ("comments.json", "versions")]
    with reserve_files(*paths, source.parent, target.parent, *locks):
        before = {p: _snapshot(p) for p in paths}
        if known is not None and (before[target] or {}).get(".") != known:
            raise ValueError(_CHANGED)
        if _replaced_sides(source, target, sides) != left:
            raise OSError(_CHANGED)
        for path in {target, *folders} - set((sides or ())[:1]):
            if scope and scope.resolve(str(path), write=True, delete=path == left) != path:
                raise OSError(_CHANGED)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".coscribe-move-") as work:
            body = Path(work) / "body"
            shutil.copy2(source, body)
            staged: dict[Path, Path | None] = {left: None} if left else {}
            if sides:
                side = Path(work) / "side"
                ignore = shutil.ignore_patterns("comments.json", "versions")
                shutil.copytree(sides[0], side, symlinks=True, ignore=ignore)
                rewrite_doc(body, side, sides[0].name, sides[1].name)
                staged[sides[1]] = side
            staged[target] = body
            if any(_snapshot(p) != value for p, value in before.items()):
                raise OSError(_CHANGED)
            written = _snapshot(body) or {}
            _publish(staged, [], lambda: None)
    return _hex(before[source]), _hex(written)


def _hex(snapshot: dict[str, bytes | None] | None) -> str:
    return ((snapshot or {}).get(".") or b"").hex()


def _is_doc_file(path: Path) -> bool:
    return path.suffix.lower() == ".md" and is_doc(
        path.read_text(encoding="utf-8", errors="replace")
    )


def move_document(
    source: Path,
    target: Path,
    *,
    overwrite: bool = False,
    scope: WorkspaceScope | None = None,
    sides: tuple[Path, Path] | None = None,
    on_move: OnMove | None = None,
    known: dict[Path, bytes] | None = None,
) -> None:
    """The file tool supplies grants and read revisions. The editor supplies its registry CAS."""
    with reserve_files(source, target, source.parent, target.parent):
        if not source.is_file():
            raise OSError(_CHANGED)
        if str(target) == str(source):
            return
        if target.exists() and source != target:
            if source.samefile(target) or not overwrite:
                raise FileExistsError(f"Destination already exists: {target.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        deck = source.suffix.lower() == target.suffix.lower() == ".pptx"
        replaced = pages_folder(target) if deck and target.exists() else None
        folder = pages_folder(source) if deck else None
        if folder:
            moved = (
                folder
                if source.parent == target.parent
                else _free_name(target.parent / folder.name, target.stem)
            )
            sides = folder, moved
        elif sides is None:
            sides = _sides(source, target)
        paths = {source, target}
        if sides:
            if sides[0] != sides[1] and _shared(source, target):
                raise ValueError(f"Another document uses the folder {sides[0].name} too")
            paths.update(sides)
        if replaced and replaced != folder:
            paths.add(replaced / MANIFEST)
        left = _replaced_sides(source, target, sides)
        if left:
            paths.add(left)
        folders = [*(sides or ()), *([left] if left else [])]
        locks = [p / name for p in folders for name in ("comments.json", "versions")]
        with reserve_files(*paths, *locks):
            _move(source, target, sides, folder, replaced, scope, known, on_move, paths, left)


def _authorize(
    scope: WorkspaceScope | None,
    paths: set[Path],
    source: Path,
    sides: tuple[Path, Path] | None,
    left: Path | None = None,
) -> None:
    if scope is None:
        return
    for path in paths:
        delete = path in (source, left) or bool(sides and path == sides[0] and path != sides[1])
        if scope.resolve(str(path), write=True, delete=delete) != path:
            raise OSError(_CHANGED)


def _doc_stage_prefix(name: str) -> str:
    # Keep even long Doc names within the filesystem limit. Recovery matches a listed
    # name, never a path supplied by a receipt in a user's folder.
    key = hashlib.sha256(os.fsencode(name)).hexdigest()[:20]
    return f".coscribe-move-doc-{key}-"


def _stage_prefix(source: Path, target: Path, sides: tuple[Path, Path] | None) -> str:
    if (
        source.parent != target.parent
        and source.suffix.lower() == target.suffix.lower() == ".md"
        and sides == (source.with_suffix(".doc"), target.with_suffix(".doc"))
    ):
        return _doc_stage_prefix(target.name)
    return ".coscribe-move-"


def interrupted_doc_moves(
    scope: WorkspaceScope, folder: Path, dirs: list[str], names: list[str]
) -> list[str]:
    """Report a published Doc on the next folder read. Never choose between copies."""
    stages = [d for d in dirs if d.startswith(".coscribe-move-doc-")]
    if not stages:
        return []
    docs = {_doc_stage_prefix(n): folder / n for n in names if n.lower().endswith(".md")}
    warnings = []
    for name in stages:
        stage = folder / name
        prefix, _, token = name.rpartition("-")
        target = docs.get(prefix + "-")
        if target is None or not re.fullmatch(r"[a-z0-9_]{8}", token):
            continue
        try:
            # Publication holds the parent until source retirement and cleanup finish.
            with reserve_files(folder):
                side = target.with_suffix(".doc")
                if (
                    any(scope.resolve(str(p)) != p for p in (stage, target, side))
                    or not target.is_file()
                    or not side.is_dir()
                    or any(stage.iterdir())
                ):
                    continue
                warnings.append(
                    f"Doc move interrupted: {scope.relative(target)}. "
                    "Check both locations before deleting either copy."
                )
                if scope.resolve(str(stage), delete=True) == stage:
                    stage.rmdir()
                    dirs.remove(name)
        except (OSError, ValueError):
            # A busy move or a read-only grant leaves the stage for a later reader.
            continue
    return warnings


def _left_behind(
    folder: Path | None, replaced: Path | None, left: Path | None
) -> dict[Path, Path | None]:
    """What the replaced document had and the moved one must not take over."""
    gone = [left] if left else []
    if replaced and replaced != folder:
        gone.append(replaced / MANIFEST)
    return dict.fromkeys(gone)


def _move(
    source: Path,
    target: Path,
    sides: tuple[Path, Path] | None,
    folder: Path | None,
    replaced: Path | None,
    scope: WorkspaceScope | None,
    known: dict[Path, bytes] | None,
    on_move: OnMove | None,
    paths: set[Path],
    left: Path | None,
) -> None:
    _authorize(scope, paths, source, sides, left)
    before = {p: _snapshot(p) for p in paths}
    for path in (source, target):
        if known and path in known and (before[path] or {}).get(".") != known[path]:
            raise ValueError(_CHANGED)
    prefix = _stage_prefix(source, target, sides)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=prefix) as work:
        body = Path(work) / "body"
        shutil.copy2(source, body)
        if _snapshot(body) != before[source]:
            raise OSError(_CHANGED)
        staged = _left_behind(folder, replaced, left)
        retire = [] if source == target else [source]
        if sides:
            old, new = sides
            copy = Path(work) / "side"
            shutil.copytree(old, copy, symlinks=True)
            if _snapshot(copy) != before[old]:
                raise OSError(_CHANGED)
            if folder:
                record = read_manifest(copy / MANIFEST)
                write_manifest(copy, {**record, "deck": str(target.resolve())}, destination=new)
            elif source.suffix.lower() == ".md" and old.name != new.name:
                rewrite_doc(body, copy, old.name, new.name)
            staged[new] = copy
            if old != new:
                retire.append(old)
        staged[target] = body
        _authorize(scope, paths, source, sides, left)
        if any(_snapshot(p) != value for p, value in before.items()):
            raise OSError(_CHANGED)

        def confirm() -> None:
            if on_move:
                on_move(source, target)

        # A renamed Doc can have new image URLs. Carry forward only our own verified bytes.
        revision = _snapshot(body) if known and source in known else None
        if (
            isinstance(on_move, RegisteredMove)
            and source.parent == target.parent
            and source != target
            and source.suffix.lower() == target.suffix.lower() == ".md"
            and sides == (source.with_suffix(".doc"), target.with_suffix(".doc"))
            and all(before[path] is None for path in staged)
        ):
            _publish_rename(on_move, source, target, staged, Path(work))
        else:
            _publish(staged, retire, confirm)
        if known is not None and revision and (digest := revision["."]) is not None:
            known[source] = digest


def publish_text(
    path: Path,
    text: str,
    encoding: str = "utf-8",
    *,
    expected: bytes | None = None,
    create_only: bool = False,
) -> None:
    """`publish_file` for text."""
    publish_file(
        path,
        lambda draft: draft.write_text(text, encoding=encoding),
        expected=expected,
        create_only=create_only,
    )


def state_path(root: Path, path: Path) -> Path:
    """Keep private records under the configured directory, without redirected children."""
    # Check containment lexically before consulting the filesystem, then
    # reject redirection within the app tree as well as escapes from it.
    relative = path.relative_to(root)
    if not relative.parts or ".." in relative.parts:
        raise ValueError("Invalid app state path")
    base = root.resolve()
    target = base / relative
    resolved = os.path.realpath(target)
    # A trailing separator excludes siblings whose names share the root's prefix.
    if not resolved.startswith(os.path.join(str(base), "")) or Path(resolved) != target:
        raise ValueError("Invalid app state path")
    return Path(resolved)


def write_state_json(path: Path, data: object, *, root: Path, indent: int | None = None) -> None:
    """Replace one private app record without reserving a user document."""
    path = state_path(root, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=indent)
    write_atomically(path, lambda tmp: tmp.write_text(text, encoding="utf-8"))


@dataclass
class RegisteredMove:
    """A registry-bound rename can record its intent outside the user's files."""

    state: Path
    identity: Callable[[Path], str | None]
    confirm: OnMove

    def __call__(self, source: Path, target: Path) -> None:
        self.confirm(source, target)


def _stamp(path: Path) -> list[Any] | None:
    """Include file identity so equal bytes at a reused name do not authorize removal."""
    snapshot = _snapshot(path)
    if snapshot is None:
        return None
    info = path.stat()
    return [
        info.st_dev,
        info.st_ino,
        {k: v.hex() if v is not None else None for k, v in snapshot.items()},
    ]


def _doc_pair(body: Path) -> tuple[Path, Path]:
    return body, body.with_suffix(".doc")


def _publish_rename(
    binding: RegisteredMove,
    source: Path,
    target: Path,
    staged: dict[Path, Path | None],
    work: Path,
) -> None:
    marker = binding.state / "doc-rename.json"
    with file_lock(marker):
        if marker.exists():
            raise OSError("An earlier Doc rename needs recovery")
        identity = binding.identity(source)
        if identity is None:
            _publish(staged, list(_doc_pair(source)), lambda: binding(source, target))
            return
        backups = {p: p.with_name(f".coscribe-{uuid4().hex}.bak") for p in _doc_pair(source)}
        record = {
            "id": identity,
            "source": source.name,
            "target": target.name,
            "work": work.name,
            "backups": [p.name for p in backups.values()],
            "before": [_stamp(p) for p in backups],
            "after": [_stamp(work / name) for name in ("body", "side")],
        }
        write_state_json(marker, record, root=binding.state)
        try:
            _publish(staged, list(backups), lambda: binding(source, target), backups)
        except OSError:
            if all(not p.exists() for p in backups.values()) and not any(
                p.exists() for p in staged
            ):
                marker.unlink()
            raise
        marker.unlink()


def recover_doc_rename(state: Path, lookup: Callable[[str], Path | None]) -> None:
    """Use the registered location as the commit point. Check every member before repair."""
    marker = state / "doc-rename.json"
    with file_lock(marker):
        if not marker.exists():
            return
        try:
            record = json.loads(marker.read_bytes())
            current = lookup(record["id"])
            if current is None:
                raise ValueError("missing registration")
            source, target = (current.with_name(record[k]) for k in ("source", "target"))
            if (
                current not in (source, target)
                or source == target
                or any(p.suffix.lower() != ".md" for p in (source, target))
            ):
                raise ValueError("changed registration")
            originals, published = _doc_pair(source), _doc_pair(target)
            work = current.with_name(record["work"])
            backups = [current.with_name(name) for name in record["backups"]]
            if (
                not work.name.startswith(".coscribe-move-")
                or work.resolve() != current.parent.resolve() / work.name
                or any(not re.fullmatch(r"[.]coscribe-[0-9a-f]{32}[.]bak", p.name) for p in backups)
            ):
                raise ValueError("invalid rename receipt")
            with reserve_files(source.parent, *originals, *published):
                restore, discard = _repair_plan(record, current, source, target, work, backups)
                for backup, old in reversed(restore):
                    backup.replace(old)
                for path in discard:
                    _discard(path)
                if work.exists():
                    work.rmdir()
                marker.unlink()
        except (KeyError, TypeError, ValueError, OSError) as exc:
            raise OSError("Doc rename recovery needs review. Keep both versions.") from exc


def _repair_plan(
    record: dict[str, Any], current: Path, source: Path, target: Path,
    work: Path, backups: list[Path]
) -> tuple[list[tuple[Path, Path]], list[Path]]:
    """Do not repair the first member until the entire group has been verified."""
    originals, published = _doc_pair(source), _doc_pair(target)
    restore = []
    discard = []
    for old, new, backup, before, after, stage in zip(
        originals,
        published,
        backups,
        record["before"],
        record["after"],
        (work / "body", work / "side"),
        strict=True,
    ):
        live, saved = _stamp(old), _stamp(backup)
        if current == source:
            if live is None and saved == before:
                restore.append((backup, old))
            elif live != before or saved is not None:
                raise ValueError("original changed")
            for path in (new, stage):
                if (stamp := _stamp(path)) is not None:
                    if stamp != after:
                        raise ValueError("replacement changed")
                    discard.append(path)
        else:
            if live is not None or _stamp(new) != after or saved not in (None, before):
                raise ValueError("confirmed group changed")
            if saved is not None:
                discard.append(backup)
    return restore, discard
