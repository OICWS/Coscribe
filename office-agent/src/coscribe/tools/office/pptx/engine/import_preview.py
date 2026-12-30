"""Incremental LibreOffice previews for imported presentations. Never used for export."""

from __future__ import annotations

import hashlib
import io
import re
import tempfile
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pypdfium2 as pdfium
from lxml import etree

from ...._pdfium import PDFIUM_LOCK

_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_SLIDE = re.compile(r"ppt/slides/slide[0-9]+\.xml")


@dataclass(frozen=True)
class _Drawing:
    shared: bytes
    slides: tuple[bytes, ...]

    def changed_page(self, old: _Drawing) -> int | None:
        if old.shared != self.shared or len(old.slides) != len(self.slides):
            return None
        changes = [i for i, value in enumerate(self.slides) if old.slides[i] != value]
        return changes[0] + 1 if len(changes) == 1 else None


# Only accessed under view_foreign._PDF_LOCK. A miss always means a full render.
_recent: OrderedDict[tuple[Path, Path], tuple[_Drawing, Path]] = OrderedDict()


def _static_slide(data: bytes) -> bool:
    slide = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    if slide.get("show", "1") not in ("1", "true"):
        return False
    return slide.find(".//{*}fld") is None and b"zoom" not in data.lower()


def _external(data: bytes) -> bool:
    links = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    return any(link.get("TargetMode", "Internal") != "Internal" for link in links)


def draft_pages(deck: Path | io.BytesIO) -> tuple[str, ...]:
    """Only static, independently addressable pages can survive another page's edit."""
    try:
        drawing = _drawing(deck, independent=True)
    except (OSError, KeyError, ValueError, BadZipFile, etree.XMLSyntaxError, RuntimeError):
        return ()
    if not drawing:
        return ()
    # Shared parts cover ordering, IDs, relationships, layout, theme and embedded data.
    return tuple(
        hashlib.sha256(drawing.shared + index.to_bytes(4, "big") + page).hexdigest()
        for index, page in enumerate(drawing.slides)
    )


def _drawing(deck: Path | io.BytesIO, *, independent: bool = False) -> _Drawing | None:
    """Require the exact same parts outside a single slide, including all relationships."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    with ZipFile(deck) as package:
        entries = package.infolist()
        if len(entries) > 4096 or sum(e.file_size for e in entries) > 64 * 1024 * 1024:
            return None
        if len({e.filename.lower() for e in entries}) != len(entries):
            return None
        shared = hashlib.sha256()
        slides = {}
        notes: set[tuple[str, str]] = set()
        owners: set[tuple[str, str]] = set()
        for entry in sorted(entries, key=lambda member: member.filename):
            name = entry.filename
            data = package.read(entry)
            # Linked content, dynamic fields and slide zooms need a fresh complete drawing.
            if name.endswith(".rels") and _external(data):
                return None
            if independent and name.endswith(".rels") and name != "ppt/_rels/presentation.xml.rels":
                # Notes link back to their owner. Any other slide dependency is uncertain.
                for rel in etree.fromstring(data, parser):
                    kind = rel.get("Type", "").rsplit("/", 1)[-1]
                    target = rel.get("Target", "")
                    if kind == "slide":
                        if not name.startswith("ppt/notesSlides/_rels/"):
                            return None
                        owners.add(
                            (
                                target,
                                "../notesSlides/" + name.rsplit("/", 1)[-1].removesuffix(".rels"),
                            )
                        )
                    elif kind == "notesSlide":
                        if not name.startswith("ppt/slides/_rels/"):
                            return None
                        notes.add(
                            ("../slides/" + name.rsplit("/", 1)[-1].removesuffix(".rels"), target)
                        )
            if _SLIDE.fullmatch(name):
                if not _static_slide(data):
                    return None
                slides[name] = hashlib.sha256(data).digest()
            else:
                shared.update(hashlib.sha256(name.encode()).digest())
                shared.update(hashlib.sha256(data).digest())
        if owners != notes or len(slides) < (1 if independent else 2):
            return None
        rels = etree.fromstring(package.read("ppt/_rels/presentation.xml.rels"), parser)
        targets = {rel.get("Id"): "ppt/" + rel.get("Target", "") for rel in rels}
        presentation = etree.fromstring(package.read("ppt/presentation.xml"), parser)
        order = [targets[node.get(_REL)] for node in presentation.findall("{*}sldIdLst/{*}sldId")]
        if set(order) != set(slides) or len(order) != len(slides):
            return None
        return _Drawing(shared.digest(), tuple(slides[name] for name in order))


def _replace_page(old: Path, single: Path, output: Path, page: int, count: int) -> bool:
    # Older versions may silently ignore PageRange. Never assume the first page is the right one.
    with (
        PDFIUM_LOCK,
        pdfium.PdfDocument(str(old)) as previous,
        pdfium.PdfDocument(str(single)) as one,
    ):
        if len(one) != 1 or len(previous) != count:
            return False
        if one.get_page_size(0) != previous.get_page_size(page - 1):
            return False
        with pdfium.PdfDocument.new() as result:
            if page > 1:
                result.import_pages(previous, list(range(page - 1)))
            result.import_pages(one)
            if page < count:
                result.import_pages(previous, list(range(page, count)))
            result.save(str(output))
    return True


def _check_slide_count(deck: Path, output: Path, drawing: _Drawing | None) -> None:
    # Some versions silently ignore export options. A shorter PDF would shift every
    # picture after a hidden slide, so reject it before it reaches the preview cache.
    try:
        if drawing:
            count = len(drawing.slides)
        else:
            with ZipFile(deck) as package:
                parser = etree.XMLParser(resolve_entities=False, no_network=True)
                root = etree.fromstring(package.read("ppt/presentation.xml"), parser)
                count = len(root.findall("{*}sldIdLst/{*}sldId"))
        with PDFIUM_LOCK, pdfium.PdfDocument(str(output)) as pdf:
            if len(pdf) != count:
                raise ValueError("Preview slide count does not match the presentation.")
    except (OSError, KeyError, BadZipFile, etree.XMLSyntaxError, pdfium.PdfiumError) as exc:
        raise ValueError("Could not verify the preview slide count.") from exc


def render_preview(
    state: Path, deck: Path, target: Path, timeout: float, convert: Callable[..., str | None]
) -> str | None:
    """Keep partial conversions private. The caller already tried Microsoft Office and WPS."""
    key = (state.resolve(), deck.resolve())
    prior = _recent.pop(key, None)
    deadline = time.monotonic() + timeout
    before = deck.stat()
    try:
        drawing = _drawing(deck)
    except (OSError, KeyError, ValueError, BadZipFile, etree.XMLSyntaxError, RuntimeError):
        drawing = None
    with tempfile.TemporaryDirectory(dir=target.parent, ignore_cleanup_errors=True) as tmp:
        output = Path(tmp) / "preview.pdf"
        program = None
        if drawing and prior and prior[1].is_file():
            page = drawing.changed_page(prior[0])
            if page is not None:
                one = Path(tmp) / "partial" / "one.pdf"
                one.parent.mkdir()
                try:
                    if convert(state, deck, one, "pdf", timeout, page=page) and _replace_page(
                        prior[1], one, output, page, len(drawing.slides)
                    ):
                        program = "LibreOffice"
                except (OSError, ValueError, pdfium.PdfiumError, RuntimeError):
                    pass
        if not program:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("Preview timed out")
            program = convert(state, deck, output, "pdf", remaining, include_hidden_slides=True)
        if not program or not output.is_file():
            return None
        _check_slide_count(deck, output, drawing)
        after = deck.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
            after.st_ctime_ns,
        ):
            raise ValueError("Presentation changed during preview")
        output.replace(target)
    if drawing:
        _recent[key] = (drawing, target)
        if len(_recent) > 8:
            _recent.popitem(last=False)
    return program
