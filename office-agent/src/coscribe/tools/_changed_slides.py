"""Which slides of a deck look different from how this request found them, so that a preview shows
the model those slides and not the whole deck again. Told by the slides' own parts and what they
draw on (layout, master, charts, pictures), not by a tool's word: scripts edit decks too."""

from __future__ import annotations

import hashlib
import posixpath
from collections.abc import Iterable
from contextvars import ContextVar
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from lxml import etree

_OFFICE = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# Not drawn on the slide that names them.
_NOT_DRAWN = {"notesSlide", "comments", "slide", "package", "handoutMaster", "tags"}
_PRESENTATION = "ppt/presentation.xml"
# By slide id, what the slide was made of when it was last looked at, or first edited.
Looks = dict[str, str]
_turn_looks: ContextVar[dict[Path, Looks] | None] = ContextVar("turn_looks", default=None)


def watch_slides() -> Any:
    return _turn_looks.set({})


def stop_watching(token: Any) -> None:
    _turn_looks.reset(token)


def began_as(deck: Path, before: bytes) -> None:
    """`deck` held `before` until this request changed it. The first call for a deck counts."""
    looks = _turn_looks.get()
    if looks is None or deck in looks or deck.suffix.lower() != ".pptx":
        return
    found = _looks(before)
    if found is not None:
        looks[deck] = dict(found)


def changed_slides(deck: Path) -> list[int]:
    """The numbers of the slides changed in this request and not shown since."""
    seen, now = (_turn_looks.get() or {}).get(deck), _read(deck)
    if seen is None or now is None:
        return []
    return [n for n, (slide, look) in enumerate(now, 1) if seen.get(slide) != look]


def were_shown(deck: Path, numbers: Iterable[int]) -> None:
    seen, now = (_turn_looks.get() or {}).get(deck), _read(deck)
    if seen is not None and now is not None:
        seen.update(now[number - 1] for number in numbers if number <= len(now))


def _read(deck: Path) -> list[tuple[str, str]] | None:
    try:
        return _looks(deck.read_bytes())
    except OSError:
        return None


def _looks(data: bytes) -> list[tuple[str, str]] | None:
    try:
        with ZipFile(BytesIO(data)) as package:
            parts = _Parts(package)
            targets = {rel: target for rel, _, target in parts.related(_PRESENTATION)}
            slides = etree.fromstring(package.read(_PRESENTATION), _parser()).iter("{*}sldId")
            return [(s.get("id", ""), parts.look(targets[s.get(_OFFICE + "id")])) for s in slides]
    except (BadZipFile, KeyError, OSError, ValueError, etree.XMLSyntaxError):
        return None


def _parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True)


class _Parts:
    def __init__(self, package: ZipFile) -> None:
        self._package = package
        self._names = set(package.namelist())
        self._known: dict[str, str] = {}

    def related(self, part: str) -> list[tuple[str, str, str]]:
        """Each relationship's id, the last word of its type, and the part it names."""
        folder, name = posixpath.split(part)
        rels = f"{folder}/_rels/{name}.rels"
        if rels not in self._names:
            return []
        found = []
        for rel in etree.fromstring(self._package.read(rels), _parser()):
            if rel.get("TargetMode") != "External":
                target = posixpath.normpath(posixpath.join("/", folder, rel.get("Target", "")))
                kind = rel.get("Type", "").rsplit("/", 1)[-1]
                found.append((rel.get("Id", ""), kind, target.lstrip("/")))
        return sorted(found)

    def look(self, part: str) -> str:
        if part in self._known:
            return self._known[part]
        # A part that leads back to itself ends here.
        self._known[part] = part
        if part not in self._names:
            return part
        digest = hashlib.sha256()
        if part.endswith(".xml"):
            # Another program writes the same XML with other quotes and another first line.
            root = etree.fromstring(self._package.read(part), _parser())
            digest.update(etree.tostring(root, method="c14n"))
        else:
            info = self._package.getinfo(part)
            digest.update(f"{info.CRC}/{info.file_size}".encode())
        for rel, kind, target in self.related(part):
            # A master names all its layouts; the slide's own one is reached from the slide.
            if kind in _NOT_DRAWN or (kind == "slideLayout" and "slideMasters/" in part):
                continue
            digest.update(f"{rel}{kind}{self.look(target)}".encode())
        self._known[part] = digest.hexdigest()
        return self._known[part]
