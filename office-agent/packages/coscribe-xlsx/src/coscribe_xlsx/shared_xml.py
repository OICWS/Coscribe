"""Retain the exact spelling of shared formulas on worksheets edited by the copy API."""

from __future__ import annotations

from typing import Any

from .parts import NAMESPACE


def _encoding(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"<\x00")):
        return "UTF-16LE"
    if data.startswith((b"\xfe\xff", b"\x00<")):
        return "UTF-16BE"
    return "UTF-8"


def _spans(data: bytes, ordinary: set[str] | None) -> list[tuple[int, int]]:
    # The copy reader already checked the worksheet and rejected DTDs. Use XML
    # events so a prefix, a quoted '>' or a tag inside a comment cannot fool us.
    from xml.parsers.expat import ParserCreate

    parser = ParserCreate(namespace_separator="}")
    tag = NAMESPACE[1:] + "f"
    cell = NAMESPACE[1:] + "c"
    in_ordinary = False
    encoding = _encoding(data)
    empty, close = "/>".encode(encoding), ">".encode(encoding)
    start: int | None = None
    spans: list[tuple[int, int]] = []

    def opened(name: str, attrs: dict[str, str]) -> None:
        nonlocal start, in_ordinary
        if name == cell and ordinary:
            in_ordinary = attrs.get("r", "") in ordinary
        if name == tag and (attrs.get("t") == "shared" or in_ordinary):
            start = parser.CurrentByteIndex

    def closed(name: str) -> None:
        nonlocal start, in_ordinary
        if name == cell:
            in_ordinary = False
        if name == tag and start is not None:
            # Expat points just past an empty element, or at the closing tag.
            stop = parser.CurrentByteIndex
            if not data.endswith(empty, start, stop):
                stop = data.index(close, stop) + len(close)
            spans.append((start, stop))
            start = None

    parser.StartElementHandler = opened
    parser.EndElementHandler = closed
    try:
        parser.Parse(data, True)
    finally:
        # Both callbacks close over the parser and the worksheet bytes.
        parser.StartElementHandler = parser.EndElementHandler = None
    return spans


def shared_elements(data: bytes, ordinary: set[str] | None) -> tuple[bytes, ...]:
    return tuple(data[i:j] for i, j in _spans(data, ordinary))


def shared_sheet_xml(root: Any, original: bytes, ordinary: set[str] | None) -> bytes:
    """Reinsert literal elements that XML serialization would otherwise normalize."""
    from lxml import etree

    data = bytes(
        etree.tostring(root, xml_declaration=True, encoding=_encoding(original), standalone=True)
    )
    parts: list[bytes] = []
    offset = 0
    for (i, j), element in zip(
        _spans(data, ordinary), shared_elements(original, ordinary), strict=True
    ):
        if data[i:j] != element:
            parts.extend((data[offset:i], element))
            offset = j
    parts.append(data[offset:])
    return b"".join(parts)
