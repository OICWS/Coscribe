"""A private candidate for a Slides edit. Only a validated build can replace the live deck."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .file_revision import CurrentFile

from coscribe_pptx import VerificationError
from coscribe_pptx.manifest import claim_pages
from coscribe_pptx.section_format import SectionError, TemplateEdit

from ...._file_locks import file_lock, replace_with_retry
from ...._panel_commit import panel_group
from ...._presentation_record import MANIFEST, read_manifest, write_manifest
from .build import DeckChangedError, _refuse_if_changed, page_files
from .history import _STATES, COMMENTS, HISTORY, read_log, state_digest


def deck_version(deck: Path, folder: Path, pages: list[Path], log: dict[str, Any]) -> str:
    # Undo can return to identical pages with a different redo branch. The marker
    # recording what the agent was told is independent of which actions are available.
    with deck.open("rb") as stream:
        package = hashlib.file_digest(stream, "sha256").hexdigest()
    sources = state_digest(folder, [*pages, folder / MANIFEST], comments=False)
    key = [str(deck.resolve()), str(folder.resolve()), package, sources, log["at"], log["states"]]
    content = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    comments = folder / COMMENTS
    discussion = hashlib.sha256(comments.read_bytes()).hexdigest() if comments.is_file() else ""
    # Two SHA-256 hex digests fit the 128-character wire limit. Pages use the first.
    return content + discussion


def _check_template(manifest: dict[str, Any], template_pages: bool) -> None:
    if manifest.get("template") or any(p.get("template_shapes") for p in manifest["pages"]):
        if not template_pages or not isinstance(manifest.get("template"), dict):
            raise TemplateEdit("template")


class UnexpectedChange(SectionError):
    user_message = "Change not saved. Unexpected changes were found. The original was kept."


@contextmanager
def revision(
    deck: Path,
    folder: Path,
    version: str | None = None,
    *,
    template_pages: bool = False,
    current: CurrentFile | None = None,
) -> Iterator[tuple[Path, Path]]:
    """The caller holds the deck lock. Only page sources and edit metadata are mutable.
    Assets stay in their original location so even references outside the folder still work."""
    with (
        claim_pages(folder, DeckChangedError),
        _candidate(deck, folder, version, template_pages, current) as candidate,
    ):
        try:
            yield candidate
        except VerificationError as exc:
            # Report a refusal without triggering a stale-page reload. A private
            # draft is still based on the current revision and remains applicable.
            raise UnexpectedChange(str(exc)) from exc


def _check_base(
    deck: Path,
    folder: Path,
    manifest: dict[str, Any],
    version: str | None,
    current_file: CurrentFile | None,
) -> None:
    if current_file is not None:
        if not version:
            raise DeckChangedError("Missing external file revision")
        current_file.check(deck, folder, manifest)
    else:
        _refuse_if_changed(deck, manifest, folder)


@contextmanager
def _candidate(
    deck: Path,
    folder: Path,
    version: str | None,
    template_pages: bool,
    current_file: CurrentFile | None = None,
) -> Iterator[tuple[Path, Path]]:
    manifest = read_manifest(folder / MANIFEST)
    _check_base(deck, folder, manifest, version, current_file)
    _check_template(manifest, template_pages)
    with (
        file_lock(folder / COMMENTS),
        tempfile.TemporaryDirectory(
            dir=folder, prefix=".slide-edit-", ignore_cleanup_errors=True
        ) as tmp,
    ):
        root = Path(tmp)
        work = root / "pages"
        work.mkdir()
        candidate = root / "candidate.pptx"
        before = page_files(folder, (".svg", ".html"))
        if [p.name for p in before] != [entry["page"] for entry in manifest["pages"]]:
            raise DeckChangedError("The list of pages has changed")
        history = folder / HISTORY
        if history.is_symlink():
            raise SectionError("invalid history")
        metadata = [folder / COMMENTS, folder / MANIFEST, history / _STATES]
        originals = {p: p.read_bytes() for p in [*before, *metadata] if p.exists()}
        for path in before:
            (work / path.name).write_bytes(originals[path])
        if folder / COMMENTS in originals:
            (work / COMMENTS).write_bytes(originals[folder / COMMENTS])
        # Snapshots are immutable. Copying all fifty on each keystroke scales with
        # the entire edit history, even when only one text box changes.
        (work / HISTORY).mkdir()
        if history / _STATES in originals:
            (work / HISTORY / _STATES).write_bytes(originals[history / _STATES])
        log = read_log(folder, changing=True)
        if version is not None and version != deck_version(deck, folder, before, log):
            raise DeckChangedError("The selection or history changed")
        prior = {s["dir"] for s in log["states"]}
        if any((history / name).is_symlink() for name in prior):
            raise SectionError("invalid history")
        write_manifest(work, {**manifest, "deck": str(candidate)})
        yield work, candidate

        built = read_manifest(work / MANIFEST)
        write_manifest(work, {**built, "deck": str(deck.resolve())}, destination=folder)
        _check_base(deck, folder, manifest, version, current_file)
        if current_file is not None:
            current_file.verify(work, candidate)
        if page_files(folder, (".svg", ".html")) != before or originals != {
            p: p.read_bytes() for p in [*before, *metadata] if p.exists()
        }:
            raise DeckChangedError("The pages changed during the build")
        targets = {folder / entry["page"] for entry in built["pages"]}
        if {p.name for p in work.iterdir() if p.suffix.lower() in (".svg", ".html")} != {
            p.name for p in targets
        }:
            raise SectionError("a slide cannot also be a picture")
        if any(path.exists() and path not in before for path in targets):
            raise SectionError("page name collision")
        current = {s["dir"] for s in read_log(work)["states"]}
        added = [history / name for name in current - prior]
        if any(path.exists() for path in added):
            raise SectionError("history name collision")
        if version is not None and version != deck_version(deck, folder, before, log):
            raise DeckChangedError("The presentation changed during the build")
        paths = [*sorted(set(before) | targets), *added, *metadata]
        _publish(deck, candidate, work, paths, originals)
        for name in prior - current:
            shutil.rmtree(history / name, ignore_errors=True)


def _publish(
    deck: Path, candidate: Path, work: Path, paths: list[Path], originals: dict[Path, bytes]
) -> None:
    folder = work.parent.parent
    token = work.parent.name.removeprefix(".slide-edit-")
    backup = folder / f".slide-backup-{token}"
    backup.mkdir()
    group = panel_group(deck, folder, backup)
    group.publish(
        candidate, work, paths, originals, replace_with_retry, inputs=(folder / "assets",)
    )
