"""Which radicals in a PDF's text are meant as radicals, and which stand for the ideograph a page
shows (⽬ for 目). A PDF maker that shares one glyph between the two maps it to one of them."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from io import BytesIO
from typing import Any, NamedTuple

from coscribe_pdf import readable

from .page_resources import drawn_objects, value

HEX = rb"<([0-9A-Fa-f]*)>"
_RADICALS = [
    c for code in (*range(0x2E80, 0x2FE0), *range(0xF900, 0xFB00)) if readable(c := chr(code)) != c
]


class Meant(NamedTuple):
    """What the documents of an edit say about their characters, read before pages leave them."""

    drawn: dict[str, set[str]]
    """Each typeface's characters, over all the fonts it was cut into."""
    spelled: frozenset[str]
    """The characters written out beside a glyph whose map says something else."""

    def apart(self, face: str) -> frozenset[str]:
        """The radicals to leave: the typeface draws the ideograph with a glyph of its own, or the
        maker writes the ideograph out where it is meant, as Cairo and Chrome do."""
        drawn = self.drawn.get(face, set())
        return frozenset(
            c
            for c in _RADICALS
            if readable(c) in self.spelled or (c in drawn and readable(c) in drawn)
        )


def meant(writer: Any, order: list[Any]) -> Meant:
    """Reads the whole of each document that `order` takes pages from, not only those pages."""
    documents = {id(d): d for d in (writer, *(page.pdf for page in order)) if d is not None}
    drawn: dict[str, set[str]] = {}
    for document in documents.values():
        for face, stream in text_maps(document.pages):
            drawn.setdefault(face, set()).update(_characters(stream.get_data()))
    if not any(c in texts for texts in drawn.values() for c in _RADICALS):
        return Meant(drawn, frozenset())
    return Meant(drawn, frozenset(c for d in documents.values() for t in _spelled(d) for c in t))


def text_maps(pages: Iterable[Any]) -> Iterator[tuple[str, Any]]:
    """Each font's ToUnicode stream once, with the typeface it belongs to: the fonts of the pages
    and of the forms they draw."""
    seen: set[int] = set()
    for page in pages:
        for holder in drawn_objects(page):
            resources = value(holder, "/Resources", {})
            for ref in value(resources, "/Font", {}).values():
                font = ref.get_object()
                for item in [font, *[d.get_object() for d in value(font, "/DescendantFonts", [])]]:
                    if "/ToUnicode" not in item:
                        continue
                    stream = item["/ToUnicode"]
                    if id(stream) not in seen and hasattr(stream, "get_data"):
                        seen.add(id(stream))
                        yield str(value(font, "/BaseFont", "")).split("+")[-1], stream


def _characters(data: bytes) -> Iterator[str]:
    """The characters a ToUnicode map names."""
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for target in re.findall(rb"<[0-9A-Fa-f]+>\s*" + HEX, block):
            yield from _reads_as(target)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for low, high, target in re.findall(
            HEX + rb"\s*" + HEX + rb"\s*(<[0-9A-Fa-f]*>|\[[^\]]*\])", block
        ):
            if target.startswith(b"["):
                for item in re.findall(HEX, target):
                    yield from _reads_as(item)
                continue
            first = _reads_as(target[1:-1])
            span = min(int(high, 16) - int(low, 16), 0xFFFF)
            if len(first) == 1:
                top = min(ord(first) + span, 0x10FFFF)
                yield from map(chr, range(ord(first), top + 1))


def _reads_as(value: bytes) -> str:
    try:
        return bytes.fromhex(value.decode()).decode("utf-16-be")
    except (UnicodeDecodeError, ValueError):
        return ""


def _spelled(document: Any) -> Iterator[str]:
    """The replacement texts (/ActualText) in what the pages draw, their property lists and the
    structure tree."""
    from pypdf.generic import read_hex_string_from_stream, read_string_from_stream

    read: set[int] = set()
    for page in document.pages:
        for holder in drawn_objects(page):
            if id(holder) in read:
                continue
            read.add(id(holder))
            for entry in value(value(holder, "/Resources", {}), "/Properties", {}).values():
                yield str(value(entry.get_object(), "/ActualText", ""))
            if holder is page:
                content = page.get_contents()
            else:
                content = holder if value(holder, "/Subtype") == "/Form" else None
            data = content.get_data() if content is not None else b""
            for found in re.finditer(rb"/ActualText\s*(?=[<(])", data):
                rest = BytesIO(data[found.end() :])
                hexadecimal = data[found.end() : found.end() + 1] == b"<"
                yield str(
                    (read_hex_string_from_stream if hexadecimal else read_string_from_stream)(rest)
                )
    pending = [value(document.root_object, "/StructTreeRoot")]
    while pending:
        item = pending.pop()
        item = item.get_object() if hasattr(item, "get_object") else item
        if isinstance(item, list):
            pending.extend(list.__iter__(item))
        elif isinstance(item, dict) and id(item) not in read:
            read.add(id(item))
            yield str(value(item, "/ActualText", ""))
            pending.append(value(item, "/K"))
