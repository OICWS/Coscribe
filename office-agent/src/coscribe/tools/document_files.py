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
from pathlib import Path
from uuid import uuid4

from ._doc_marker import is_doc
from ._document_commit import reserve_files as reserve_files
from ._file_locks import write_atomically
from ._move_doc import rewrite_doc
from ._presentation_record import MANIFEST, _free_name, pages_folder, read_manifest, write_manifest
from ._workspace import WorkspaceScope

OnMove = Callable[[Path, Path], None]
_CHANGED = "The document changed during the move. Refresh the file and try again."


_NAME = rb"name\s*=\s*[\"']coscribe[\"']"
_CONTENT = rb"content\s*=\s*[\"']dashboard[\"']"
_MARKER = re.compile(
    rb"<meta\s+(?:" + _NAME + rb"\s+" + _CONTENT + rb"|" + _CONTENT + rb"\s+" + _NAME + rb")",
    re.IGNORECASE,
)
# The marker belongs in the head; a page is not read further to find it.
_HEAD_BYTES = 8192


def is_dashboard(page: bytes) -> bool:
    return _MARKER.search(page[:_HEAD_BYTES]) is not None


def dashboard_folder(page: Path) -> Path:
    return page.with_name(f"{page.stem}.dashboard")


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


def _retire(path: Path, rollback: ExitStack, backups: list[Path]) -> None:
    if path.exists():
        backup = path.replace(path.with_name(f".coscribe-{uuid4().hex}.bak"))
        rollback.callback(backup.replace, path)
        backups.append(backup)


def _publish(
    staged: dict[Path, Path | None],
    retire: list[Path],
    confirm: Callable[[], None],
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
            _retire(path, rollback, backups)
        confirm()
        rollback.pop_all()
    for backup in backups:
        _discard(backup)


def _sides(source: Path, target: Path) -> tuple[Path, Path] | None:
    if source.suffix.lower() == ".md" and source.with_suffix(".doc").is_dir():
        if is_doc(source.read_text(encoding="utf-8", errors="replace")):
            return source.with_suffix(".doc"), target.with_suffix(".doc")
    if source.suffix.lower() in (".html", ".htm") and dashboard_folder(source).is_dir():
        with source.open("rb") as stream:
            if is_dashboard(stream.read(_HEAD_BYTES)):
                return dashboard_folder(source), dashboard_folder(target)
    if source.name.lower().endswith(".design.json") and source.with_suffix("").is_dir():
        return source.with_suffix(""), target.with_suffix("")
    return None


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
            old, new = sides
            if old != new and new.exists() and (
                not overwrite or not target.exists() or deck or not new.is_dir()
            ):
                raise FileExistsError(f"Destination already exists: {new.name}")
            if old in target.parents or new in source.parents or new == target:
                raise OSError("The move overlaps the document's own files")
            paths.update(sides)
        if replaced and replaced != folder:
            paths.add(replaced / MANIFEST)
        locks = [p / name for p in sides or () for name in ("comments.json", "versions")]
        with reserve_files(*paths, *locks):
            _move(source, target, sides, folder, replaced, scope, known, on_move, paths)


def _authorize(
    scope: WorkspaceScope | None, paths: set[Path], source: Path, sides: tuple[Path, Path] | None
) -> None:
    if scope is None:
        return
    for path in paths:
        delete = path == source or bool(sides and path == sides[0] and path != sides[1])
        if scope.resolve(str(path), write=True, delete=delete) != path:
            raise OSError(_CHANGED)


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
) -> None:
    _authorize(scope, paths, source, sides)
    before = {p: _snapshot(p) for p in paths}
    for path in (source, target):
        if known and path in known and (before[path] or {}).get(".") != known[path]:
            raise ValueError(_CHANGED)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".coscribe-move-") as work:
        body = Path(work) / "body"
        shutil.copy2(source, body)
        if _snapshot(body) != before[source]:
            raise OSError(_CHANGED)
        staged: dict[Path, Path | None] = {}
        retire = [] if source == target else [source]
        if replaced and replaced != folder:
            staged[replaced / MANIFEST] = None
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
        _authorize(scope, paths, source, sides)
        if any(_snapshot(p) != value for p, value in before.items()):
            raise OSError(_CHANGED)

        def confirm() -> None:
            if on_move:
                on_move(source, target)

        # A renamed Doc can have new image URLs. Carry forward only our own verified bytes.
        revision = _snapshot(body) if known and source in known else None
        _publish(staged, retire, confirm)
        if known is not None and revision and (digest := revision["."]) is not None:
            known[source] = digest


def publish_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Replace a reserved document as a whole, including on a failed staged write."""
    with reserve_files(path):
        write_atomically(path, lambda stage: stage.write_text(text, encoding=encoding))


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
