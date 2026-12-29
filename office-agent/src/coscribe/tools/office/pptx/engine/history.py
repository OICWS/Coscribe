"""A deck's pages as they were after each build, for undo and redo in the Slides panel (design §9).

Every build records the folder's pages (and their comments) under `.history/`, one state per
build, labelled with who made it: "coscribe" for the model's builds, "you" for the panel's. A
state equal to the last one is not recorded again. Undo puts the previous state's pages back;
a new change after an undo drops the states that were undone.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

from coscribe_pptx.manifest import archive_digest, package_digest
from coscribe_pptx.section_format import SectionError, TemplateEdit

from .....state_files import keep_damaged, read_state, write_state
from ...._presentation_record import MANIFEST, read_manifest, write_manifest

HISTORY = ".history"
_STATES = "states.json"
_KEEP = 50
COMMENTS = "comments.json"


def slide_id(manifest: dict[str, Any], stem: str) -> str:
    """Old builds have no ID table. Derive a deck-local ID without upgrading on read."""
    value = manifest.get("slide_ids", {}).get(stem)
    return value if isinstance(value, str) else hashlib.sha256(stem.encode()).hexdigest()[:32]


def arrange_ids(folder: Path, renamed: dict[str, str | None]) -> None:
    """Move IDs in the private candidate before its build assigns IDs to new pages."""
    manifest = read_manifest(folder / MANIFEST)
    manifest["slide_ids"] = {
        new: slide_id(manifest, old) for old, new in renamed.items() if new is not None
    }
    write_manifest(folder, manifest)


def assign_slide_ids(
    manifest: dict[str, Any], previous: dict[str, Any], pages: list[Path], *, restoring: bool
) -> None:
    # Preserve the snapshot digest and implicit IDs when restoring a legacy build.
    if restoring and "slide_ids" not in previous:
        return
    known = previous.get("slide_ids")
    if known is None:
        known = {Path(p["page"]).stem for p in previous.get("pages", [])}
    manifest["slide_ids"] = {
        p.stem: slide_id(previous, p.stem) if p.stem in known else uuid4().hex for p in pages
    }


def actions(log: dict[str, Any]) -> dict[str, Any]:
    states, at = log["states"], log["at"]
    return {
        "undo": states[at].get("by") if at > 0 and states[at].get("by") != "powerpoint" else None,
        "redo": states[at + 1].get("by") if 0 <= at < len(states) - 1 else None,
    }


def _next_number(folder: Path, log: dict[str, Any]) -> int:
    # The folders count too: after a damaged record the kept pages are there but not listed.
    kept = [int(p.name) for p in (folder / HISTORY).glob("*") if p.name.isdecimal()]
    return max([*kept, *(int(s["dir"]) for s in log["states"])], default=0) + 1


def build_records(folder: Path) -> list[Path]:
    """The metadata and undo copies a build can create, for the chat's before-write check."""
    from .build import page_files
    from .design_check import DESIGN_SYSTEM

    root = folder / HISTORY
    target = root / str(_next_number(folder, read_log(folder)))
    pages = page_files(folder, (".svg", ".html"))
    return [
        folder / MANIFEST,
        folder / DESIGN_SYSTEM,
        root / _STATES,
        *(target / p.name for p in [*pages, folder / COMMENTS] if p.is_file()),
    ]


def record_state(
    folder: Path, pages: list[Path], by: str, *, replacement: bytes | None = None
) -> None:
    root = folder / HISTORY
    log = read_log(folder, changing=True)
    inputs = _build_inputs(folder)
    digest = _digest(folder, pages, inputs)
    states = log["states"][: log["at"] + 1]
    if states and states[-1].get("digest") == digest:
        return
    number = _next_number(folder, log)
    target = root / str(number)
    target.mkdir(parents=True)
    for page in [*pages, folder / COMMENTS]:
        if page.is_file():
            shutil.copy2(page, target / page.name)
    state = {"dir": str(number), "by": by, "digest": digest, **inputs}
    if replacement is not None and states and "file" in states[-1]:
        from .file_revision import archive

        state["replacement"] = archive(
            target, replacement, read_manifest(folder / MANIFEST), states[-1]["file"]["epoch"]
        )
    states.append(state)
    # A long run of panel edits must not evict the build they started from.
    # A new branch also ends any pending redo of that run.
    if len(states) > 1:
        states[-2].pop("redo_through", None)
    last_build = next((s for s in reversed(states) if s.get("by") == "coscribe"), None)
    boundary = next((s for s in reversed(states) if s.get("by") == "powerpoint"), None)
    # Reserve both starting points before filling the remaining slots.
    # Keeping an older build must never push out the first Office revision.
    kept = {s["dir"] for s in (last_build, boundary) if s is not None}
    for state in reversed(states):
        if len(kept) == _KEEP:
            break
        kept.add(state["dir"])
    states = [s for s in states if s["dir"] in kept]
    for dropped in log["states"]:
        if dropped["dir"] not in kept:
            shutil.rmtree(root / dropped["dir"], ignore_errors=True)
    _write_log(folder, {**log, "states": states, "at": len(states) - 1})


def read_log(folder: Path, *, changing: bool = False) -> dict[str, Any]:
    """The recorded states and which one the pages are now, and `told`, the state coscribe was
    last told the user's changes up to; empty when nothing was recorded or the record is not in
    the shape this module writes. A caller `changing` it never writes over one it can't read."""
    path = folder / HISTORY / _STATES
    log = read_state(path, dict, changing=changing)
    try:
        states = log["states"]
        at = int(log["at"])
        if isinstance(states, list) and all(
            isinstance(s, dict) and isinstance(s.get("dir"), str) and s["dir"].isdecimal()
            for s in states
        ):
            told = log.get("told")
            found = {"states": states, "at": min(at, len(states) - 1)}
            return {**found, "told": told} if isinstance(told, str) else found
    except (ValueError, KeyError, TypeError):
        pass
    if changing and log:
        keep_damaged(path)
    return {"states": [], "at": -1}


def restore_state(folder: Path, source: Path, pages: list[Path]) -> None:
    """Puts the selected state into the panel's private candidate."""
    # The target can contain an image deleted from the current deck. Its own
    # receipt must drive both the snapshot check and the candidate rebuild.
    states = read_log(folder)["states"]
    saved_state = next((s for s in states if s["dir"] == source.name), None)
    if saved_state is None:
        raise ValueError("unrecorded history entry")
    manifest = read_manifest(folder / MANIFEST)
    # Undo must never rebuild older pages with a different template.
    if saved_state.get("template") != manifest.get("template"):
        raise TemplateEdit("different template in history")
    for key in ("pictures", "slide_ids"):
        manifest.pop(key, None)
        if key in saved_state:
            manifest[key] = saved_state[key]
    write_manifest(folder, manifest)
    for page in pages:
        page.unlink()
    for saved in source.iterdir():
        if saved.is_symlink() or (
            saved.name != COMMENTS and saved.suffix.lower() not in (".svg", ".html")
        ):
            raise ValueError("invalid history entry")
        shutil.copy2(saved, folder / saved.name)
    if not (source / COMMENTS).is_file():
        (folder / COMMENTS).unlink(missing_ok=True)


_CORE = "docProps/core.xml"
_DATE = rb"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z?"
_CLOCK = re.compile(rb"(?<=>)" + _DATE + rb"(?=</dcterms:(?:created|modified)>)")


def _restore_dates(data: bytes, dates: list[str]) -> bytes:
    # XlsxWriter stamps core properties independently of the ZIP headers.
    if not isinstance(dates, list) or not all(
        isinstance(d, str) and re.fullmatch(_DATE, d.encode()) for d in dates
    ):
        raise SectionError("Invalid workbook timestamps.")
    original = iter(dates)
    return _CLOCK.sub(lambda m: next(original, "").encode("ascii"), data)


def _timestamps(archive: ZipFile) -> dict[str, Any]:
    stamps = {}
    last = None
    for i, member in enumerate(archive.infolist()):
        if member.date_time != last:
            stamps[str(i)] = last = member.date_time
    return stamps


def remember_archive(folder: Path, deck: Path) -> None:
    """Preserve ZIP and chart metadata without retaining copies of the embedded assets."""
    log = read_log(folder, changing=True)
    state = log["states"][log["at"]]
    workbooks = {}
    with ZipFile(deck) as archive:
        state["zip_times"] = _timestamps(archive)
        for name in archive.namelist():
            if name.startswith("ppt/embeddings/") and name.endswith(".xlsx"):
                with ZipFile(io.BytesIO(archive.read(name))) as book:
                    core = book.read(_CORE) if _CORE in book.namelist() else b""
                    workbooks[name] = {
                        "times": _timestamps(book),
                        "dates": [d.decode("ascii") for d in _CLOCK.findall(core)],
                    }
    state["workbooks"] = workbooks
    state["zip_digest"] = archive_digest(deck, "")
    _write_log(folder, log)


def _restamp(
    archive: ZipFile,
    out: ZipFile,
    stamps: dict[str, Any],
    *,
    workbooks: dict[str, Any] | None = None,
    dates: list[str] | None = None,
) -> None:
    if not isinstance(stamps, dict) or "0" not in stamps:
        raise SectionError("Missing original ZIP timestamps.")
    for i, member in enumerate(archive.infolist()):
        if str(i) in stamps:
            values = stamps[str(i)]
            if (
                not isinstance(values, list)
                or len(values) != 6
                or not all(type(v) is int and 0 <= v <= 2107 for v in values)
                or values[0] < 1980
            ):
                raise SectionError("Invalid original ZIP timestamp.")
            stamp = datetime(*values).timetuple()[:6]
        member.date_time = stamp
        data = archive.read(member)
        if (
            workbooks
            and member.filename.startswith("ppt/embeddings/")
            and member.filename.endswith(".xlsx")
            and member.filename in workbooks
        ):
            saved = workbooks[member.filename]
            buffer = io.BytesIO()
            with ZipFile(io.BytesIO(data)) as book, ZipFile(buffer, "w") as rebuilt:
                _restamp(book, rebuilt, saved["times"], dates=saved["dates"])
            data = buffer.getvalue()
        elif dates and member.filename == _CORE:
            data = _restore_dates(data, dates)
        out.writestr(member, data)


def restore_archive(folder: Path, candidate: Path, state: dict[str, Any]) -> None:
    """Only restore metadata on the validated rebuild. History supplies no chart data."""
    stamps = state.get("zip_times")
    if not stamps or state.get("zip_digest") == archive_digest(candidate, ""):
        return
    restored = candidate.with_suffix(".zip")
    with ZipFile(candidate) as archive, ZipFile(restored, "w") as out:
        _restamp(archive, out, stamps, workbooks=state.get("workbooks"))
    if archive_digest(restored, "") != state.get("zip_digest"):
        raise SectionError("The original presentation could not be reproduced.")
    restored.replace(candidate)
    manifest = read_manifest(folder / MANIFEST)
    manifest["package"] = package_digest(candidate)
    manifest["archive"] = archive_digest(candidate, manifest["package"])
    write_manifest(folder, manifest)


def set_position(folder: Path, at: int, *, discard: bool = False) -> None:
    log = read_log(folder, changing=True)
    states = log["states"]
    previous = states[log["at"]]
    previous.pop("redo_through", None)
    if discard:
        # Remember the actual stopping point even if an earlier undo left later
        # edits in the log. State metadata is covered by the deck version.
        states[at]["redo_through"] = previous["dir"]
    _write_log(folder, {**log, "at": at})


def mark_told(folder: Path, state: str) -> None:
    """Notes that coscribe was told about the pages as of `state` (a state's `dir`)."""
    _write_log(folder, {**read_log(folder, changing=True), "told": state})


def _write_log(folder: Path, log: dict[str, Any]) -> None:
    write_state(folder / HISTORY / _STATES, log, indent=1)


def _build_inputs(folder: Path) -> dict[str, Any]:
    manifest = read_manifest(folder / MANIFEST)
    return {
        key: manifest[key]
        for key in ("pictures", "template", "slide_ids", "file")
        if key in manifest
    }


def state_digest(folder: Path, pages: list[Path], *, comments: bool = True) -> str:
    return _digest(folder, pages, _build_inputs(folder), comments=comments)


def snapshot_digest(snapshot: Path, folder: Path, pages: list[Path]) -> str:
    """Verify the saved discussion with the pages and inputs being restored."""
    return _digest(snapshot, pages, _build_inputs(folder))


def _digest(
    folder: Path, pages: list[Path], inputs: dict[str, Any], *, comments: bool = True
) -> str:
    digest = hashlib.sha256()
    for page in [*pages, folder / COMMENTS] if comments else pages:
        if page.is_file():
            digest.update(page.name.encode() + b"\0" + page.read_bytes() + b"\0")
    # Preserve the digest of historical snapshots without picture records.
    if any(inputs.values()):
        digest.update(json.dumps(inputs, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()
