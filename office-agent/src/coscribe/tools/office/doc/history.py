"""The versions of a Doc the editor has held, so a change made behind it (by coscribe) can be undone
from the editor and done again (decision 0025, as 0019 does for Word files). They are kept in the
Doc's side folder: they travel with it. A version is kept the first time the editor reads or saves
it; the person's own saves since a version are one step."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from ..._file_locks import file_lock
from .files import DocFileChanged, _describe_doc, _write_atomically, side_folder, version_of

_KEEP = 20


class VersionGone(Exception):
    """The version asked for is no longer kept."""


def _folder(path: Path) -> Path:
    return side_folder(path) / "versions"


def _entries(folder: Path) -> list[dict[str, Any]]:
    try:
        found = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return found if isinstance(found, list) else []


def prune(folder: Path, kept: set[str]) -> None:
    for old in folder.glob("*.md"):
        if old.stem not in kept:
            old.unlink(missing_ok=True)


def _append(entries: list[dict[str, Any]], version: str, source: str) -> bool:
    if entries and entries[-1]["version"] == version:
        return False
    # The person's saves while they type are one step. An external edit ends it.
    if source == "you" and entries and entries[-1]["source"] == "you":
        entries.pop()
    entries.append({"version": version, "source": source, "at": time.time()})
    return True


def plan_versions(folder: Path, before: bytes, after: bytes) -> tuple[dict[Path, bytes], set[str]]:
    """Plan both versions under the history lock. Discard old snapshots only after success."""
    index = folder / "index.json"
    entries = json.loads(index.read_bytes()) if index.exists() else []
    outputs = {}
    for data, source in ((before, "seen"), (after, "you")):
        version = version_of(data)
        _append(entries, version, source)
        outputs[folder / f"{version}.md"] = data
    entries = entries[-_KEEP:]
    outputs[index] = json.dumps(entries).encode()
    return outputs, {entry["version"] for entry in entries}


def recover_index(path: Path) -> None:
    """Called under the history lock before observing or extending a previous save."""
    folder = _folder(path)
    intent = folder / ".block-save.json"
    if not intent.is_file():
        return
    record = json.loads(intent.read_bytes())
    if record.get("verified") or "previous_index" not in record:
        return
    # Only undo this particular attempted index over the exact original body.
    # Never replace a later external edit or an index already rolled back.
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["base"]["source"]:
        return
    index = folder / "index.json"
    if (
        not index.is_file()
        or hashlib.sha256(index.read_bytes()).hexdigest() != record["history"]["index.json"]
    ):
        return
    previous = record["previous_index"]
    if previous is None:
        index.unlink()
    else:
        _write_atomically(index, previous.encode("utf-8"))


def _keep(path: Path, data: bytes, source: str) -> str:
    version = version_of(data)
    folder = _folder(path)
    with file_lock(folder):
        recover_index(path)
        entries = _entries(folder)
        if not _append(entries, version, source):
            return version
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{version}.md").write_bytes(data)
        entries = entries[-_KEEP:]
        prune(folder, {e["version"] for e in entries})
        (folder / "index.json").write_text(json.dumps(entries), encoding="utf-8")
    return version


def remember_version(path: Path, source: str) -> str:
    """Keeps the file as it is now (source: `seen` when the editor read it, `you` after its save,
    `restore` after an undo or redo) and returns its version."""
    return _keep(path, path.read_bytes(), source)


def restore_version(path: Path, expected: str, target: str) -> dict[str, Any]:
    """Puts a kept version back as the file, over the version the editor holds; the version it
    replaces is kept, so the step can be taken back. `DocFileChanged` over a newer file,
    `VersionGone` for a version no longer kept."""
    with file_lock(path):
        current = path.read_bytes()
        if version_of(current) != expected:
            raise DocFileChanged
        kept = _folder(path) / f"{target}.md"
        if not target.isalnum() or not kept.is_file():
            raise VersionGone
        _keep(path, current, "seen")
        # Bytes, not text: reading as text turns a CRLF file into LF, so the version put back
        # would not be the one that was kept.
        data = kept.read_bytes()
        restored = _describe_doc(path, data, data.decode("utf-8"))
        _write_atomically(path, data)
        _keep(path, data, "restore")
        return restored
