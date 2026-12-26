"""A Doc on disk, for the editor (decision 0025): read as blocks with the version of the file, and
saved as edits to named blocks. A save over a file that changed since the editor read it is refused,
as for a Word file (decision 0019); the per-block text each edit carries is the second guard."""

from __future__ import annotations

import hashlib
import json
from contextlib import suppress
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..._doc_marker import version_from_digest
from ..._doc_marker import version_of as version_of
from ..._document_commit import CommitFiles, ReservationBusy, SingleFileCommit, reserve_files
from ..._file_locks import file_lock, write_atomically
from .blocks import BlocksRefused, Delete, Edit, Insert, Replace, apply_edits, read_doc

_MAX_BYTES = 5 * 1024 * 1024


class DocFileChanged(Exception):
    """The file changed since the editor read it; it has to be read again."""


def side_folder(path: Path) -> Path:
    """The folder beside a Doc that holds what is not its text: kept versions, and later its
    comments and pictures (decision 0025)."""
    return path.with_suffix(".doc")


def _read_text(path: Path) -> tuple[bytes, str]:
    data = path.read_bytes()
    if len(data) > _MAX_BYTES:
        raise ValueError("This Doc is too large to edit here")
    return data, data.decode("utf-8")


def read_doc_source(path: Path, expected: str | None) -> str:
    """Check the very bytes that will be converted, even if the file is replaced during export."""
    data, source = _read_text(path)
    if expected is not None and version_of(data) != expected:
        raise DocFileChanged
    return source


def read_doc_file(path: Path) -> dict[str, Any]:
    """The Doc's version, title and blocks (`index`, `kind`, `text`). `NotADoc` for a markdown
    file without the marker, `ValueError` for one that is not text."""
    data, source = _read_text(path)
    return _describe_doc(path, data, source)


def _describe_doc(path: Path, data: bytes, source: str) -> dict[str, Any]:
    doc = read_doc(source)
    heading = next((b.text.lstrip("# ").strip() for b in doc.blocks if b.kind == "heading"), "")
    return {
        "version": version_of(data),
        "title": str(doc.meta.get("title") or heading or path.stem),
        "blocks": [{"index": b.index, "kind": b.kind, "text": b.text} for b in doc.blocks],
    }


def _edit_of(raw: Any) -> Edit:
    if not isinstance(raw, dict):
        raise BlocksRefused("An edit is an object")
    op = raw.get("op")
    try:
        if op == "replace":
            return Replace(int(raw["index"]), str(raw["expected"]), str(raw["text"]))
        if op == "insert":
            return Insert(int(raw["after"]), str(raw["text"]))
        if op == "delete":
            return Delete(int(raw["index"]), str(raw["expected"]))
    except (KeyError, TypeError, ValueError):
        raise BlocksRefused("An edit is missing a field") from None
    raise BlocksRefused("An edit is replace, insert or delete")


def _write_atomically(path: Path, data: bytes) -> None:
    write_atomically(path, lambda tmp: tmp.write_bytes(data))


class _BlockSave(SingleFileCommit):
    def __init__(self, path: Path, version: str, edits: list[Any]) -> None:
        self.path = path
        self.folder = side_folder(path) / "versions"
        self.edits = [_edit_of(raw) for raw in edits]
        self.retired: set[str] = set()
        self.recovered: dict[str, str] | None = None
        super().__init__(
            {"version": version, "edits": edits},
            {"actor": "editor", "action": "doc.blocks", "operation_id": uuid4().hex},
            self._receipt,
        )

    def _receipt(self, evidence: dict[str, Any]) -> None:
        if "expected" not in evidence:
            return
        # The latest intent travels with the snapshots. Keep paths and block text out.
        record = {key: evidence[key] for key in ("operation_id", "request", "base", "expected")}
        record["history"] = {
            p.name: hashlib.sha256(b).hexdigest() for p, b in self.companions.items()
        }
        file = self.folder / ".block-save.json"
        if evidence.get("verified"):
            # The history and body are already verified. Losing this acknowledgement must
            # never cause the editor to reapply an edit.
            with suppress(OSError):
                _write_atomically(file, json.dumps({**record, "verified": True}).encode())
        else:
            self.folder.mkdir(parents=True, exist_ok=True)
            # The old snapshot files survive until confirmation. Retain their small
            # index in the intent in case replacing it during rollback fails too.
            index = self.folder / "index.json"
            record["previous_index"] = (
                index.read_bytes().decode("utf-8") if index.exists() else None
            )
            _write_atomically(file, json.dumps(record).encode())

    def resolve(self) -> CommitFiles:
        # Pictures are uploaded separately. Bind their bytes without loading them into the editor.
        assets = side_folder(self.path) / "assets"
        pictures = tuple(sorted(p for p in assets.glob("*") if not p.is_symlink() and p.is_file()))
        return CommitFiles({"source": self.path}, self.path, pictures)

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        from .history import plan_versions

        before = inputs["source"].getvalue()
        if len(before) > _MAX_BYTES:
            raise ValueError("This Doc is too large to edit here")
        updated = apply_edits(before.decode("utf-8"), self.edits)
        data = updated.encode("utf-8")
        if len(data) > _MAX_BYTES:
            raise ValueError("This Doc is too large to edit here")
        saved = _describe_doc(self.path, data, updated)
        self.companions, self.retired = plan_versions(self.folder, before, data, self.recovered)
        stage.write_bytes(data)
        return saved

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return version_of(data.getvalue()) == str(report["version"])


def save_doc_edits(path: Path, version: str, edits: list[Any]) -> dict[str, Any]:
    """Publish the named blocks with both history snapshots, or leave the draft unsaved."""
    path = path.resolve()
    save = _BlockSave(path, version, edits)
    try:
        # Keep the existing in-process order. Cross-process contention is a
        # stale edit, including while recovering an interrupted history index.
        with file_lock(path), file_lock(save.folder), reserve_files(path):
            return _publish_blocks(save, version)
    except ReservationBusy as exc:
        raise DocFileChanged from exc


def _publish_blocks(save: _BlockSave, version: str) -> dict[str, Any]:
    from .history import prune, recover_index

    path = save.path
    try:
        save.recovered = recover_index(path)
        save.capture()
        # The commit checks the complete captured hash again before publishing.
        if version_from_digest(save.evidence["base"]["source"]) != version:
            raise DocFileChanged
        saved = save.commit(save.resolve())
    except ValueError as exc:
        if str(exc) == save.changed:
            raise DocFileChanged from exc
        raise
    with suppress(OSError):
        prune(save.folder, save.retired)
    return saved
