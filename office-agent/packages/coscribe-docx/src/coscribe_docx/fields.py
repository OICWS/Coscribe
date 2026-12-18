"""Read protected Word fields from package bytes without opening external links."""

from __future__ import annotations

import hashlib
import posixpath
from collections.abc import Iterator
from io import BytesIO
from typing import Any
from zipfile import ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
Fields = dict[str, Any]


def _parse(data: bytes) -> Any:
    from lxml import etree

    return etree.fromstring(
        data, parser=etree.XMLParser(resolve_entities=False, remove_blank_text=True)
    )


def _xml(node: Any) -> tuple[Any, ...]:
    # Namespace prefixes and attribute order are serialization choices.
    children = tuple(_xml(child) for child in node if isinstance(child.tag, str))
    return node.tag, dict(node.attrib), node.text, children


def body_fields(data: bytes) -> Fields:
    root = _parse(data)
    fields: Fields = {}
    # A section break can live inside the very paragraph the user selected.
    for i, section in enumerate(root.iter(W + "sectPr"), 1):
        for kind in ("header", "footer"):
            for ref in section.findall(W + kind + "Reference"):
                role = ref.get(W + "type")
                fields[f"{kind} section {i} {role}"] = ref.get(_R + "id")
                section.remove(ref)
        fields[f"section {i}"] = _xml(section)
        section.clear()
    # Inner paragraphs (for example text boxes) have their own scope.
    paragraphs = list(root.iter(W + "p"))
    for i, paragraph in reversed(list(enumerate(paragraphs, 1))):
        fields[f"paragraph ID {i}"] = paragraph.attrib.pop(W14 + "paraId", None)
        props = paragraph.find(W + "pPr")
        if props is not None:
            fields[f"paragraph properties {i}"] = _xml(props)
            paragraph.remove(props)
        fields[f"paragraph {i}"] = _xml(paragraph)
        paragraph.clear()
    fields["body structure"] = _xml(root.find(W + "body"))
    return fields


def _relationships(
    package: ZipFile, source: str
) -> Iterator[tuple[str, dict[str, str], str | None]]:
    base, name = posixpath.split(source)
    rels = posixpath.join(base, "_rels", name + ".rels")
    for rel in _parse(package.read(rels)) if rels in package.namelist() else ():
        path = None
        if rel.get("TargetMode") != "External":
            path = posixpath.normpath(posixpath.join(base, rel.get("Target"))).lstrip("/")
        yield rel.get("Id"), dict(rel.attrib), path


def _story(package: ZipFile, story: str) -> tuple[Any, ...]:
    # A hyperlink can be redirected or a logo replaced without touching the
    # story XML. External targets are compared as links, never fetched.
    dependencies = {
        rid: (attrs, hashlib.sha256(package.read(path)).digest() if path is not None else None)
        for rid, attrs, path in _relationships(package, story)
    }
    return _xml(_parse(package.read(story))), dependencies


def _related(package: ZipFile, main: str, fields: Fields) -> dict[str, bytes]:
    parts: dict[str, bytes] = {}
    stories: dict[str, str] = {}
    for rid, attrs, path in _relationships(package, main):
        fields[f"relationship {rid}"] = attrs
        if path is None:
            continue
        kind = attrs["Type"].rsplit("/", 1)[-1]
        if kind in ("styles", "numbering"):
            parts[kind] = package.read(path)
        elif kind == "settings":
            # Sections keep both references even when Word stops using the even story.
            flag = _parse(package.read(path)).find(W + "evenAndOddHeaders")
            if flag is not None and flag.get(W + "val", "true") not in ("false", "off", "0"):
                fields["settings evenAndOddHeaders"] = True
        elif kind in ("header", "footer"):
            stories[rid] = path
    # An absent reference means inheritance. Never materialize the effective
    # header when checking it, even when both stories show identical words.
    for key, value in fields.items():
        if key.startswith(("header section ", "footer section ")):
            try:
                fields[key] = (value, _story(package, stories[value]))
            except KeyError as exc:
                raise ValueError(f"Unresolved Word reference for {key}") from exc
    return parts


def _definitions(data: bytes) -> Fields:
    root = _parse(data)
    fields: Fields = {}
    tags = {
        W + "style": ("style", "styleId"),
        W + "abstractNum": ("numbering", "abstractNumId"),
        W + "num": ("list", "numId"),
    }
    for child in list(root):
        if child.tag in tags:
            kind, attr = tags[child.tag]
            fields[f"{kind} {child.get(W + attr)}"] = _xml(child)
            root.remove(child)
    fields["defaults"] = _xml(root)
    return fields


def snapshot(data: bytes, main: str = "word/document.xml") -> tuple[Fields, dict[str, bytes]]:
    """Read body and related fields, retaining shared definitions for lazy comparison."""
    with ZipFile(BytesIO(data)) as package:
        fields = body_fields(package.read(main))
        return fields, _related(package, main, fields)


def compare_fields(
    original: bytes, candidate: bytes, main: str = "word/document.xml"
) -> tuple[Fields, Fields]:
    before, shared = snapshot(original, main)
    after, saved = snapshot(candidate, main)
    # Styles can dwarf the document body. Parse individual definitions only
    # if the shared part changed, including a part being added or dropped.
    for kind in shared.keys() | saved.keys():
        if shared.get(kind) == saved.get(kind):
            continue
        for fields, parts in ((before, shared), (after, saved)):
            if kind in parts:
                definitions = _definitions(parts[kind])
                fields[kind + " defaults"] = definitions.pop("defaults")
                fields.update(definitions)
    return before, after
