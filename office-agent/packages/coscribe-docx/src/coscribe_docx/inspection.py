"""Bounded, revision-specific addresses for the paragraphs of a Word document."""

from __future__ import annotations

import hashlib
import re
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from itertools import islice
from typing import Any
from zipfile import BadZipFile, ZipFile

from .comparison import anchor_parts
from .package import _CT_NS, _REL_NS, LINKS, W14, Package, W
from .walk import paragraph_places

MAX_DOCX_BYTES = 64 * 1024 * 1024
MAX_PARAGRAPHS = 100
MAX_TEXT = 32_000
_OFF = ("false", "0", "off")


@dataclass(frozen=True)
class ParagraphLocation:
    paragraph: int
    """The one-based paragraph number used in the package comparison."""
    place: str
    """The path on the page, counting each table and each row and grid column from one."""
    paragraph_id: str | None
    text: str | None
    reason: str | None


@dataclass(frozen=True)
class DocumentSnapshot:
    revision: str
    paragraphs: tuple[ParagraphLocation, ...]
    next_offset: int | None
    reason: str | None


def _check_relationships(package: Package) -> None:
    # Package can recover a missing main link for reading. An anchor must
    # agree with the one document and settings part Word will open.
    for path, kind in (("_rels/.rels", "officeDocument"), (package.rels, "settings")):
        root = package.xml(path)
        links = [
            link
            for link in (root if root is not None else ())
            if link.get("Type") == f"{LINKS}/{kind}"
        ]
        if kind == "settings" and root is None:
            continue
        if (
            root is None
            or root.tag != f"{{{_REL_NS}}}Relationships"
            or len(links) > 1
            or (kind == "officeDocument" and not links)
            or any(
                link.tag != f"{{{_REL_NS}}}Relationship"
                or not link.get("Target")
                or link.get("TargetMode", "Internal") != "Internal"
                for link in links
            )
        ):
            what = "document" if kind == "officeDocument" else "settings"
            raise ValueError(f"Missing or ambiguous Word {what} relationship.")
    types = package.xml("[Content_Types].xml")
    declarations = [
        entry.get("ContentType")
        for entry in (types if types is not None else ())
        if entry.tag == f"{{{_CT_NS}}}Override"
        and entry.get("PartName", "").casefold() == f"/{package.main}".casefold()
    ]
    expected = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    if types is None or types.tag != f"{{{_CT_NS}}}Types" or declarations != [expected]:
        raise ValueError("Missing or unsupported .docx content type.")


def _refusal(package: Package, names: set[str]) -> str | None:
    if any(n.startswith("_xmlsignatures/") or n.endswith("vbaproject.bin") for n in names):
        return "Signed or macro-enabled Word files are read-only."
    for part, _ in package.types("settings"):
        settings = package.xml(part)
        if settings is None or settings.tag != W + "settings":
            return "The linked Word settings are missing or invalid."
        for node in settings:
            if node.tag == W + "writeProtection" or (
                node.tag == W + "documentProtection" and node.get(W + "enforcement") not in _OFF
            ):
                return "The Word document is protected."
            if node.tag == W + "trackRevisions" and node.get(W + "val") not in _OFF:
                return "The document requires tracked changes."
    if package.strict:
        return "Strict Open XML is read-only."
    return None


def inspect_package(data: bytes) -> tuple[Package, str | None]:
    if len(data) > MAX_DOCX_BYTES:
        raise ValueError("The Word file exceeds 64 MiB.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            names = {name.casefold() for name in archive.namelist()}
            if len(names) != len(archive.infolist()):
                raise ValueError("Duplicate Word package parts.")
            if sum(info.file_size for info in archive.infolist()) > 100 * 1024 * 1024:
                raise ValueError("The expanded Word file exceeds 100 MiB.")
        package = Package(data)
        if package.document.tag != W + "document" or len(package.document.findall(W + "body")) != 1:
            raise ValueError("Expected a single Word document body.")
        _check_relationships(package)
        return package, _refusal(package, names)
    except (BadZipFile, RuntimeError, SyntaxError, KeyError) as exc:
        raise ValueError("Cannot read this Word package. Check for damage or encryption.") from exc


def _anchor(element: Any) -> str | None:
    # Stop before joining a long paragraph or making a per-character edit map.
    words = []
    remaining = MAX_TEXT
    for word in anchor_parts(element):
        remaining -= len(word)
        if remaining < 0:
            return None
        words.append(word)
    return "".join(words)


def locations(package: Package, offset: int = 0) -> Iterator[tuple[Any, ParagraphLocation]]:
    # The walk omits e.g. the continuation of a merged cell. Those paragraphs still
    # occupy a position in the comparison, even on a later page of the inspection.
    indexes = {p: i for i, p in enumerate(package.document.iter(W + "p"), 1)}
    ids = Counter(p.get(W14 + "paraId", "").upper() for p in indexes)
    places = paragraph_places(package.document.find(W + "body"))
    for place, element in islice(places, offset, None):
        identity = element.get(W14 + "paraId")
        reason = None
        if identity is not None and not re.fullmatch("[0-9a-fA-F]{8}", identity):
            reason = "Invalid Word paragraph ID."
            identity = None
        elif identity and ids[identity.upper()] != 1:
            reason = "Ambiguous Word paragraph ID."
        elif next(element.iterancestors(W + "sdt"), None) is not None:
            reason = "This paragraph belongs to a content control."
        text = _anchor(element)
        if text is None:
            reason = f"Paragraph exceeds {MAX_TEXT} characters. No partial anchor returned."
        yield element, ParagraphLocation(indexes[element], place, identity, text, reason)


def inspect_document(
    data: bytes, *, offset: int = 0, limit: int = MAX_PARAGRAPHS
) -> DocumentSnapshot:
    """Return one page of body paragraphs, including those in cells and text boxes.

    The offset counts visible paragraphs. An omitted text or a refusal cannot
    serve as an edit target. A change to any part starts a new revision.
    """
    if type(offset) is not int or not 0 <= offset <= sys.maxsize:
        raise ValueError("Expected a non-negative paragraph offset within the document limit.")
    if type(limit) is not int or not 1 <= limit <= MAX_PARAGRAPHS:
        raise ValueError(f"Expected a paragraph limit from 1 to {MAX_PARAGRAPHS}.")
    package, reason = inspect_package(data)
    page: list[ParagraphLocation] = []
    remaining = MAX_TEXT
    next_offset = None
    for _, item in locations(package, offset):
        length = len(item.text or "")
        if len(page) == limit or length > remaining:
            next_offset = offset + len(page)
            break
        page.append(item)
        remaining -= length
    return DocumentSnapshot(hashlib.sha256(data).hexdigest(), tuple(page), next_offset, reason)
