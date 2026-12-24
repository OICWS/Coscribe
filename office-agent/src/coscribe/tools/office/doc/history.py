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


def _entries(folder: Path, recovered: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Do not use an incomplete index to decide which versions can be retired."""
    try:
        found = json.loads((folder / "index.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        found = []
    if not isinstance(found, list) or any(
        not isinstance(row, dict)
        or not isinstance(row.get("version"), str)
        or not isinstance(row.get("source"), str)
        for row in found
    ):
        raise ValueError("Invalid Doc version index")
    try:
        snapshots = {p.stem for p in folder.iterdir() if p.suffix == ".md"}
    except FileNotFoundError:
        snapshots = set()
    indexed = {row["version"] for row in found}
    if not indexed and snapshots:
        # A verified interrupted first save can leave its own staged snapshots behind.
        # An empty index on its own proves nothing about who wrote those files.
        if recovered is None or any(
            recovered.get(f"{v}.md")
            != hashlib.sha256((folder / f"{v}.md").read_bytes()).hexdigest()
            for v in snapshots
        ):
            raise ValueError("Doc snapshots have no version index")
    if not indexed <= snapshots:
        raise ValueError("Doc version index refers to missing snapshots")
    return found


def prune(folder: Path, retired: set[str]) -> None:
    for old in folder.glob("*.md"):
        if old.stem in retired:
            old.unlink(missing_ok=True)


def _append(entries: list[dict[str, Any]], version: str, source: str) -> bool:
    if entries and entries[-1]["version"] == version:
        return False
    # The person's saves while they type are one step. An external edit ends it.
    if source == "you" and entries and entries[-1]["source"] == "you":
        entries.pop()
    entries.append({"version": version, "source": source, "at": time.time()})
    return True


def plan_versions(
    folder: Path, before: bytes, after: bytes, recovered: dict[str, str] | None = None
) -> tuple[dict[Path, bytes], set[str]]:
    """Plan both versions under the history lock. Discard old snapshots only after success."""
    index = folder / "index.json"
    entries = _entries(folder, recovered)
    previous = {row["version"] for row in entries}
    outputs = {}
    for data, source in ((before, "seen"), (after, "you")):
        version = version_of(data)
        _append(entries, version, source)
        outputs[folder / f"{version}.md"] = data
    entries = entries[-_KEEP:]
    outputs[index] = json.dumps(entries).encode()
    return outputs, previous - {entry["version"] for entry in entries}


def recover_index(path: Path) -> dict[str, str] | None:
    """Called under the history lock before observing or extending a previous save."""
    folder = _folder(path)
    intent = folder / ".block-save.json"
    if not intent.is_file():
        return None
    record = json.loads(intent.read_bytes())
    if record.get("verified") or "previous_index" not in record:
        return None
    # Only undo this particular attempted index over the exact original body.
    # Never replace a later external edit or an index already rolled back.
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["base"]["source"]:
        return None
    index = folder / "index.json"
    try:
        current = index.read_bytes()
    except FileNotFoundError:
        current = None
    previous = record["previous_index"]
    history: dict[str, str] = record["history"]
    if current == (None if previous is None else previous.encode("utf-8")):
        return history
    if current is None or hashlib.sha256(current).hexdigest() != history["index.json"]:
        return None
    if previous is None:
        index.unlink()
    else:
        _write_atomically(index, previous.encode("utf-8"))
    return history


def _kept(folder: Path, version: str) -> bytes | None:
    """The snapshot's bytes, or None when it is gone or no longer holds the version it is named
    after."""
    try:
        data = (folder / f"{version}.md").read_bytes()
    except FileNotFoundError:
        return None
    return data if version_of(data) == version else None


def _keep(path: Path, data: bytes, source: str) -> str:
    version = version_of(data)
    folder = _folder(path)
    with file_lock(folder):
        recovered = recover_index(path)
        entries = _entries(folder, recovered)
        previous = {entry["version"] for entry in entries}
        added = _append(entries, version, source)
        folder.mkdir(parents=True, exist_ok=True)
        snapshot = folder / f"{version}.md"
        # An interrupted block save leaves snapshots no index names; they are not ours to remove.
        created = not snapshot.exists()
        if _kept(folder, version) is None:
            _write_atomically(snapshot, data)
        if not added:
            return version
        entries = entries[-_KEEP:]
        # The index first: one that names a snapshot already removed stops the whole history,
        # and so does a first snapshot that no index names.
        try:
            _write_atomically(folder / "index.json", json.dumps(entries).encode("utf-8"))
        except OSError:
            if created:
                snapshot.unlink(missing_ok=True)
            raise
        prune(folder, previous - {e["version"] for e in entries})
    return version


def remember_version(path: Path, source: str) -> str:
    """Keeps the file as it is now (source: `seen` when the editor read it, `you` after its save,
    `restore` after an undo or redo) and returns its version."""
    return _keep(path, path.read_bytes(), source)


def restore_version(path: Path, expected: str, target: str) -> dict[str, Any]:
    """Puts a kept version back as the file, over the version the editor holds; the version it
    replaces is kept, so the step can be taken back. `DocFileChanged` over a newer file,
    `VersionGone` for a version no longer kept, or whose kept bytes are not that version."""
    with file_lock(path):
        current = path.read_bytes()
        if version_of(current) != expected:
            raise DocFileChanged
        # Bytes, not text: reading as text turns a CRLF file into LF, so the version put back
        # would not be the one that was kept.
        data = _kept(_folder(path), target) if target.isalnum() else None
        if data is None:
            raise VersionGone
        _keep(path, current, "seen")
        restored = _describe_doc(path, data, data.decode("utf-8"))
        _write_atomically(path, data)
        _keep(path, data, "restore")
        return restored
