"""A revision of a generated deck saved outside Coscribe.

A rebuild receipt belongs to the pages. An Office file has a second, exact
identity. Neither can grant permission to overwrite the other. History binds
both to the same snapshot inside the existing grouped card transaction.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from coscribe_pptx.inspection import MAX_DECK_BYTES, inspect_deck
from coscribe_pptx.manifest import MANIFEST, read_manifest, source_hash, write_manifest
from coscribe_pptx.section_format import SectionError

from . import file_order, local_edit
from .build import DeckChangedError, _refuse_if_changed, page_files
from .history import (
    COMMENTS,
    HISTORY,
    read_log,
    record_state,
    set_position,
    snapshot_digest,
    state_digest,
)
from .picture_inputs import check_pictures

_ARCHIVE = "office.bin"
_PROOF = "pages.json"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _comments(folder: Path) -> bytes | None:
    path = folder / COMMENTS
    if path.is_symlink():
        raise SectionError("Invalid discussion")
    return path.read_bytes() if path.exists() else None


def _proof(record: dict[str, Any]) -> bytes:
    receipt = {k: v for k, v in record.items() if k not in ("deck", "file")}
    return json.dumps(receipt, sort_keys=True, ensure_ascii=False).encode()


def _sources(folder: Path, record: dict[str, Any]) -> list[Path]:
    entries = record["pages"]
    pages = page_files(folder, (".svg", ".html"))
    if (
        record.get("template")
        or not record.get("package")
        or not isinstance(record.get("pictures"), dict)
        or [f.name for f in pages] != [entry["page"] for entry in entries]
        or any(
            f.is_symlink() or source_hash(f.read_text(encoding="utf-8")) != entry["source"]
            for f, entry in zip(pages, entries, strict=True)
        )
    ):
        raise DeckChangedError("Unverified or unbuilt page changes")
    return pages


def _file(data: bytes, record: dict[str, Any]) -> str:
    snapshot = inspect_deck(data)
    if snapshot.reason or len(snapshot.slides) != len(record["pages"]):
        raise DeckChangedError(snapshot.reason or "The number of slides changed")
    return snapshot.revision


def archive(target: Path, data: bytes, record: dict[str, Any], epoch: str) -> dict[str, str]:
    proof = _proof(record)
    (target / _ARCHIVE).write_bytes(data)
    (target / _PROOF).write_bytes(proof)
    return {"epoch": epoch, "pages": _digest(proof), "sha256": _digest(data)}


@dataclass(frozen=True)
class CurrentFile:
    data: bytes
    root: Path
    original: dict[str, Any]
    epoch: str
    order: file_order.Order | None = None

    def _verified(self, data: bytes, record: dict[str, Any]) -> str:
        if self.order is None:
            return _file(data, record)
        if file_order.verified_order(data) != self.order:
            raise DeckChangedError("The PowerPoint slide list changed")
        return _digest(data)

    @classmethod
    def open(
        cls, deck: Path, folder: Path, root: Path, *, source_edit: bool = False
    ) -> CurrentFile:
        if deck.stat().st_size > MAX_DECK_BYTES:
            raise DeckChangedError("The file is too large for a native edit")
        record = read_manifest(folder / MANIFEST)
        _sources(folder, record)
        data = deck.read_bytes()
        # A source edit proves the complete live list instead of assuming that
        # every file slide still occupies its original position in the pages.
        order = file_order.verified_order(data) if source_edit else None
        digest = _digest(data) if order is not None else _file(data, record)
        prior = record.get("file", {})
        epoch = uuid4().hex
        if prior.get("sha256") == digest:
            if prior["pages"] != _digest(_proof(record)):
                raise DeckChangedError("The page proof changed")
            epoch = prior["epoch"]
        return cls(data, root, record, epoch, order)

    @classmethod
    def for_history(
        cls, deck: Path, folder: Path, root: Path, log: dict[str, Any], target: int
    ) -> CurrentFile:
        state = log["states"][target]
        current = cls.open(
            deck, folder, root, source_edit="file" in state and "file" in log["states"][log["at"]]
        )
        if current.original.get("file"):
            return current
        _refuse_if_changed(deck, current.original, folder)
        # A generated copy has no file owner. Only the exact replacement can
        # undo into an external edit. A later local edit can undo to that copy.
        marker = state.get("replacement")
        if marker is None:
            marker = log["states"][log["at"]].get("replacement", {})
            if marker.get("sha256") != _digest(current.data) or marker.get("pages") != _digest(
                _proof(current.original)
            ):
                raise DeckChangedError("Different generation")
        return replace(current, epoch=marker["epoch"])

    def check(self, deck: Path, folder: Path, record: dict[str, Any]) -> None:
        if record != self.original or deck.read_bytes() != self.data:
            raise DeckChangedError("The presentation changed during the edit")
        _sources(folder, record)

    def save(self, work: Path, data: bytes, record: dict[str, Any], *, by: str) -> None:
        pages = _sources(work, record)
        proof = _proof(record)
        marker = {
            "epoch": self.epoch,
            "pages": _digest(proof),
            "sha256": self._verified(data, record),
        }
        # A panel comment changes the discussion, never the PowerPoint revision.
        if by == "powerpoint" and marker == self.original.get("file"):
            self._verify_snapshot(work, work.parent.parent, data)
            return
        write_manifest(work, {**record, "file": marker})
        record_state(work, pages, by)
        log = read_log(work)
        state = log["states"][log["at"]]
        if state.get("file") != marker or state.get("digest") != state_digest(work, pages):
            raise SectionError("Missing file snapshot")
        target = work / HISTORY / state["dir"]
        # The transaction only stages new snapshots. Existing ones stay immutable.
        if target.is_dir():
            archive(target, data, record, self.epoch)

    def restore(self, work: Path, target: int, candidate: Path, *, discard: bool) -> None:
        folder = work.parent.parent
        log = read_log(work)
        now = log["states"][log["at"]]
        state = log["states"][target]
        marker = state.get("replacement") or state.get("file", {})
        if (
            now.get("file") != self.original.get("file")
            or marker.get("epoch") != self.epoch
            or (now.get("file") and now["file"]["epoch"] != self.epoch)
        ):
            raise DeckChangedError("Undo cannot cross an external save")
        source = folder / HISTORY / state["dir"]
        if source.is_symlink() or any(f.is_symlink() for f in source.iterdir()):
            raise SectionError("Invalid file history")
        proof = (source / _PROOF).read_bytes()
        data = (source / _ARCHIVE).read_bytes()
        if _digest(proof) != marker["pages"] or _digest(data) != marker["sha256"]:
            raise SectionError("Damaged history")
        record = {**json.loads(proof), "deck": str(candidate)}
        if "file" in state:
            record["file"] = marker
        saved = _sources(source, record)
        if now.get("file") and "file" in state:
            if [f.name for f in saved] != [e["page"] for e in self.original["pages"]]:
                raise SectionError("Different page order")
        else:
            # A verified new generation can have its own inventory. Replace
            # the staged copies only, after both manifests proved their pages.
            for prior in _sources(work, self.original):
                prior.unlink()
        for page in saved:
            (work / page.name).write_bytes(page.read_bytes())
        write_manifest(work, record)
        candidate.write_bytes(data)
        set_position(work, target, discard=discard)

    def verify(self, work: Path, candidate: Path) -> None:
        self._verify_snapshot(work, work.parent.parent, candidate.read_bytes())

    def _verify_snapshot(self, work: Path, folder: Path, data: bytes) -> None:
        record = read_manifest(work / MANIFEST)
        pages = _sources(work, record)
        log = read_log(work)
        state = log["states"][log["at"]]
        if ("replacement" in state) == ("file" in state):
            raise SectionError("Ambiguous file history")
        marker = state.get("replacement") or record["file"]
        snapshot = work / HISTORY / state["dir"]
        if not snapshot.exists():
            snapshot = folder / HISTORY / state["dir"]
        if (
            marker["epoch"] != self.epoch
            or _digest(_proof(record)) != marker["pages"]
            or self._verified(data, record) != marker["sha256"]
            or state.get("file") != record.get("file")
            or snapshot.is_symlink()
            or any(f.is_symlink() for f in snapshot.iterdir())
            or state.get("digest") != snapshot_digest(snapshot, work, pages)
            or _comments(work) != _comments(folder)
            or (snapshot / _PROOF).read_bytes() != _proof(record)
            or (snapshot / _ARCHIVE).read_bytes() != data
            or any((snapshot / p.name).read_bytes() != p.read_bytes() for p in pages)
        ):
            raise SectionError("Unverified file revision")
        if record["pictures"]:
            inputs = local_edit.live_inputs(pages, folder, self.root, data, record, -1)
            if inputs is None:
                raise SectionError("Unverified picture")
            check_pictures(record, inputs, restoring=True)
