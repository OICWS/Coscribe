"""The portable build manifest and its page, slide and package fingerprints."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pptx import Presentation

from .compiler import PageReport

MANIFEST = "build.json"


@contextmanager
def claim_pages(folder: Path, conflict: type[Exception] = ValueError) -> Iterator[None]:
    """One local publisher per build.json, even when the deck and manifest are replaced.

    Do not queue an edit behind a competing build and silently adopt its new base.
    The OS releases the claim on process exit, including an interrupted panel save.
    """
    message = "Deck conflict. Another writer is building these pages. Reopen the deck."
    if sys.platform == "win32":
        # Exclusive creation never opens an existing file or follows an existing link.
        # Windows deletes the marker on the last close, including process termination.
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_TEMPORARY
        try:
            handle = os.open(folder / ".coscribe-publish.lock", flags)
        except (FileExistsError, PermissionError) as exc:
            raise conflict(message) from exc
    else:
        import fcntl

        # The directory is stable across atomic replacements. No lockfile to unlink.
        handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if sys.platform != "win32":
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise conflict(message) from exc
        yield
    finally:
        os.close(handle)


def read_manifest(path: Path) -> dict[str, Any]:
    """The last build's record, with its deck as an absolute path; one that is missing or not
    in the shape this module writes counts as no build, so the deck at its path is treated as
    not built from these pages."""
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("deck"), str):
        return {}
    entries = data.get("pages")
    keys = {"page", "source", "slide"}
    if not isinstance(entries, list) or not all(
        isinstance(e, dict) and keys <= e.keys() for e in entries
    ):
        return {}
    return {**data, "deck": str((path.parent / data["deck"]).resolve())}


def write_manifest(
    folder: Path, record: dict[str, Any], *, destination: Path | None = None
) -> None:
    try:
        deck = os.path.relpath(record["deck"], (destination or folder).resolve())
    except ValueError:  # another drive on Windows
        deck = record["deck"]
    (folder / MANIFEST).write_text(
        json.dumps({**record, "deck": deck}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def package_digest(deck: Path) -> str:
    """Hash every package member, independent of ZIP order, timestamps and compression."""
    digest = hashlib.sha256()
    with zipfile.ZipFile(deck) as archive:
        for member in sorted(archive.infolist(), key=lambda entry: entry.filename):
            if member.is_dir():
                continue
            digest.update(member.filename.encode("utf-8") + b"\0")
            with archive.open(member) as stream:
                content = hashlib.sha256()
                while block := stream.read(256 * 1024):
                    content.update(block)
                digest.update(content.digest())
    return digest.hexdigest()


def slide_hashes(deck: Path) -> list[str]:
    """One hash per slide over its XML and everything it points to, so a changed picture
    counts as a changed slide too."""
    return [slide_digest(slide) for slide in Presentation(str(deck)).slides]


def slide_digest(slide: Any) -> str:
    digest = hashlib.sha256(slide.part.blob)
    for rel in sorted(slide.part.rels.values(), key=lambda r: r.rId):
        digest.update(f"{rel.rId} {rel.reltype} {rel.target_ref}".encode())
        if not rel.is_external:
            digest.update(rel.target_part.blob)
    return digest.hexdigest()


def picture_inputs(pages: list[PageReport]) -> dict[str, str]:
    # The reference belongs to the source, so renumbering a page or moving the whole
    # folder keeps it. Only fingerprints go into the manifest and undo log.
    inputs: dict[str, str] = {}
    for page in pages:
        for href, digest in page.image_inputs:
            key = hashlib.sha256(href.encode("utf-8")).hexdigest()
            if inputs.setdefault(key, digest) != digest:
                # A non-panel authoring build can report errors and still write a preview.
                # Neither observed version is evidence for a subsequent card edit.
                inputs[key] = ""
                page.errors.append("A picture changed during the build. Check it and build again.")
                page.picture_error = True
                page.unsafe_to_publish = True
    return inputs


def archive_digest(deck: Path, package: str) -> str:
    # Bind the fast check to the recorded content digest. An intact ZIP must
    # not make a damaged package record look valid.
    with deck.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256")
    digest.update(package.encode("ascii"))
    return digest.hexdigest()


def output_digest(out: Path) -> str | None:
    """Even a confirmed replacement is for the bytes at the start of this build."""
    try:
        return archive_digest(out, "")
    except FileNotFoundError:
        return None


def source_hash(text: str) -> str:
    """Match the builder's universal newlines even for SVG strings decoded from bytes."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
