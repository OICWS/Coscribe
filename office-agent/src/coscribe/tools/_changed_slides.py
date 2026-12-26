"""Which slides of a deck look different from how this request found them, so that a preview shows
the model those slides and not the whole deck again. Told by the slides' own parts and what they
draw on (layout, master, charts, pictures), not by a tool's word: scripts edit decks too."""

from __future__ import annotations

import hashlib
import posixpath
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from lxml import etree

from ..runtime import current_agent

_OFFICE = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# Not drawn on the slide that names them.
_NOT_DRAWN = {"notesSlide", "comments", "slide", "package", "handoutMaster", "tags"}
_PRESENTATION = "ppt/presentation.xml"
# By slide id, what the slide was made of when it was last looked at, or first edited.
Looks = dict[str, str]
Capability = tuple[str, str, str]


@dataclass(frozen=True)
class DeckLook:
    revision: bytes
    slides: tuple[tuple[str, str], ...]
    hidden: bool


@dataclass
class _Picture:
    deck: Path
    look: DeckLook
    shown: tuple[int, ...]
    changed: tuple[int, ...]
    accepted: bool = False
    stale: bool = False


@dataclass
class _TurnLooks:
    seen: dict[Path, Looks] = field(default_factory=dict)
    pictures: dict[str, _Picture] = field(default_factory=dict)
    models: dict[str, tuple[Capability, bool]] = field(default_factory=dict)
    unavailable: dict[tuple[str, Capability, Path], Looks] = field(default_factory=dict)


_turn_looks: ContextVar[_TurnLooks | None] = ContextVar("turn_looks", default=None)


def watch_slides() -> Any:
    return _turn_looks.set(_TurnLooks())


def stop_watching(token: Any) -> None:
    _turn_looks.reset(token)


def began_as(deck: Path, before: bytes) -> None:
    """`deck` held `before` until this request changed it. The first call for a deck counts."""
    turn = _turn_looks.get()
    if turn is None or deck in turn.seen or deck.suffix.lower() != ".pptx":
        return
    found = _looks(before)
    if found is not None:
        turn.seen[deck] = dict(found.slides)


def deck_look(deck: Path) -> DeckLook | None:
    turn = _turn_looks.get()
    return _read(deck) if turn is not None and deck in turn.seen else None


def changed_slides(deck: Path, look: DeckLook | None = None) -> list[int]:
    """The numbers of the slides changed in this request and not shown since."""
    turn = _turn_looks.get()
    if turn is None or deck not in turn.seen:
        return []
    now = look if look is not None else _read(deck)
    if now is None:
        return []
    seen = turn.seen[deck]
    return [n for n, (slide, digest) in enumerate(now.slides, 1) if seen.get(slide) != digest]


def same_deck(deck: Path, look: DeckLook) -> bool:
    try:
        with deck.open("rb") as source:
            return hashlib.file_digest(source, "sha256").digest() == look.revision
    except OSError:
        return False


def _numbered(look: DeckLook, numbers: Iterable[int]) -> Looks:
    return dict(look.slides[number - 1] for number in numbers if 1 <= number <= len(look.slides))


def were_shown(deck: Path, numbers: Iterable[int], look: DeckLook) -> bool:
    """A receipt must be for the revision actually drawn, not a later edit."""
    turn = _turn_looks.get()
    if turn is None or deck not in turn.seen or not same_deck(deck, look):
        return False
    turn.seen[deck].update(_numbered(look, numbers))
    return True


def no_picture_notice(numbers: Iterable[int]) -> str:
    shown = ", ".join(map(str, numbers))
    return (
        f"Changed slides ({shown}) were not visually verified: this model is not known to read "
        "pictures at its endpoint. Do not repeat PreviewSlides just to get a picture "
        "for this model."
    )


def unsupported_picture(deck: Path, look: DeckLook, changed: list[int]) -> str | None:
    """Remember refusals by capability and revision, separately from visually seen slides."""
    turn = _turn_looks.get()
    actor = current_agent.get()
    model = turn.models.get(actor) if turn is not None else None
    if turn is None or model is None or model[1]:
        return None
    unavailable = turn.unavailable.setdefault((actor, model[0], deck), {})
    unavailable.update(_numbered(look, changed))
    return no_picture_notice(
        n for n in changed if unavailable.get(look.slides[n - 1][0]) == look.slides[n - 1][1]
    )


def register_slide_picture(
    deck: Path, look: DeckLook, shown: list[int], changed: list[int]
) -> str | None:
    """The opaque receipt stays in the tool result until the model request is built."""
    turn = _turn_looks.get()
    if turn is None or not same_deck(deck, look):
        return None
    token = uuid4().hex
    turn.pictures[token] = _Picture(deck, look, tuple(shown), tuple(changed))
    return token


def settle_slide_picture(token: str, capability: Capability, sees: bool) -> str | None:
    """None means an image may be forwarded; otherwise the truthful text replacing it."""
    turn = _turn_looks.get()
    actor = current_agent.get()
    if turn is not None:
        turn.models[actor] = capability, sees
    picture = turn.pictures.get(token) if turn is not None else None
    if picture is None:
        return "This earlier picture is not verified for the current request."
    if not sees:
        assert turn is not None
        turn.unavailable.setdefault((actor, capability, picture.deck), {}).update(
            _numbered(picture.look, picture.changed)
        )
        return no_picture_notice(picture.changed)
    valid = not picture.stale and (
        same_deck(picture.deck, picture.look) if picture.accepted
        else were_shown(picture.deck, picture.shown, picture.look)
    )
    if not valid:
        picture.stale = True
        return (
            "The deck changed before the picture could be shown; "
            "the changed slides are not visually verified."
        )
    picture.accepted = True
    return None


def _read(deck: Path) -> DeckLook | None:
    try:
        return _looks(deck.read_bytes())
    except OSError:
        return None


def _looks(data: bytes) -> DeckLook | None:
    try:
        with ZipFile(BytesIO(data)) as package:
            parts = _Parts(package)
            related = parts.related(_PRESENTATION)
            targets = {rel: target for rel, _, target in related}
            presentation = etree.fromstring(package.read(_PRESENTATION), _parser(style=True))
            shared = parts.shared_look(presentation, related)
            slides = []
            hidden = False
            # Section lists repeat slide ids without relationships to the actual slides.
            for slide in presentation.iterfind("{*}sldIdLst/{*}sldId"):
                target = targets[slide.get(_OFFICE + "id")]
                root = etree.fromstring(package.read(target), _parser())
                hidden |= root.get("show", "1") in ("0", "false")
                digest = hashlib.sha256(shared)
                digest.update(parts.look(target).encode())
                slides.append((slide.get("id", ""), digest.hexdigest()))
            return DeckLook(hashlib.sha256(data).digest(), tuple(slides), hidden)
    except (BadZipFile, KeyError, OSError, ValueError, etree.XMLSyntaxError):
        return None


def _parser(*, style: bool = False) -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=style)


def _style_xml(node: Any) -> bytes:
    try:
        return bytes(etree.tostring(node, method="c14n", exclusive=True, with_comments=False))
    except etree.C14NError:
        # A nonstandard namespace must not make a changed style disappear from the preview.
        return bytes(etree.tostring(node))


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

    def shared_look(self, presentation: Any, related: list[tuple[str, str, str]]) -> bytes:
        # These inputs can affect any slide without a link from the slide or its master.
        # Hashing the whole presentation would count reordering, notes and editor settings.
        size = presentation.find("{*}sldSz")
        geometry = f"{size.get('cx')}/{size.get('cy')}".encode() if size is not None else b""
        digest = hashlib.sha256(geometry)
        for key in ("firstSlideNum", "showSpecialPlsOnTitleSld", "strictFirstAndLastChars"):
            digest.update(f"{key}={presentation.get(key, '')}".encode())
        for name in ("defaultTextStyle", "kinsoku", "embeddedFontLst"):
            node = presentation.find("{*}" + name)
            if node is not None:
                digest.update(_style_xml(node))
        for rel, kind, target in sorted(related, key=lambda item: item[1]):
            if kind in ("tableStyles", "theme", "font"):
                # Font faces address their data by id. The table and theme links are implicit.
                key = rel if kind == "font" else kind
                digest.update(key.encode())
                digest.update(self.look(target, style=kind != "font").encode())
        return digest.digest()

    def look(self, part: str, *, style: bool = False) -> str:
        if part in self._known:
            return self._known[part]
        # A part that leads back to itself ends here.
        self._known[part] = part
        if part not in self._names:
            return part
        digest = hashlib.sha256()
        if style:
            data = self._package.read(part)
            try:
                digest.update(_style_xml(etree.fromstring(data, _parser(style=True))))
            except etree.XMLSyntaxError:
                # Keep a byte-level comparison even when the renderer must repair the style.
                digest.update(data)
        elif part.endswith(".xml"):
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
