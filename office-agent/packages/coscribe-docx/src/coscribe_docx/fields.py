"""Read protected Word fields from package bytes without opening external links."""

from __future__ import annotations

import hashlib
import posixpath
from collections.abc import Iterator
from io import BytesIO
from typing import Any
from zipfile import ZipFile

from .package import _parse as parse_part
from .package import checked_link, part_path
from .remainder import entries, remainder, same_xml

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
    return _body(_parse(data))


def _body(root: Any) -> Fields:
    """Take the body apart. Only the root element is left whole."""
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


def _rels(source: str) -> str:
    base, name = posixpath.split(source)
    return posixpath.join(base, "_rels", name + ".rels")


def _relationships(
    package: ZipFile, source: str
) -> Iterator[tuple[str, dict[str, str], str | None]]:
    for rel in entries(package, _rels(source)):
        path = None
        if rel.get("TargetMode") != "External":
            path = part_path(source, rel.get("Target"))
        yield rel.get("Id"), dict(rel.attrib), path


def _story(package: ZipFile, story: str) -> tuple[Any, ...]:
    # A hyperlink can be redirected or a logo replaced without touching the
    # story XML. External targets are compared as links, never fetched.
    dependencies = {
        rid: (attrs, hashlib.sha256(package.read(path)).digest() if path is not None else None)
        for rid, attrs, path in _relationships(package, story)
    }
    return _xml(_parse(package.read(story))), dependencies


def _related(package: ZipFile, main: str, fields: Fields, seen: set[str]) -> dict[str, bytes]:
    parts: dict[str, bytes] = {}
    stories: dict[str, str] = {}
    for rid, attrs, path in _relationships(package, main):
        fields[f"relationship {rid}"] = attrs
        if path is None:
            continue
        kind = attrs["Type"].rsplit("/", 1)[-1]
        if kind in ("styles", "numbering"):
            parts[kind] = package.read(path)
            seen.add(path)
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
                seen.update((stories[value], _rels(stories[value])))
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


def _split_bookmarks(root: Any, fields: Fields) -> None:
    """Bookmarks with only one end left. Word drops them, and links to them stop working."""
    starts = {node.get(W + "id"): node.get(W + "name") for node in root.iter(W + "bookmarkStart")}
    ends = {node.get(W + "id") for node in root.iter(W + "bookmarkEnd")}
    for key, name in starts.items():
        if key not in ends:
            fields[f"split bookmark {name}"] = True
    for key in ends - starts.keys():
        fields[f"split bookmark end {key}"] = True


def _read(package: ZipFile, main: str) -> tuple[Fields, dict[str, bytes], set[str], Any]:
    root = _parse(package.read(main))
    broken: Fields = {}
    _split_bookmarks(root, broken)
    fields = _body(root) | broken
    seen = {main, _rels(main)}
    return fields, _related(package, main, fields, seen), seen, root


def _main(package: ZipFile) -> str | None:
    if "_rels/.rels" not in package.namelist():
        return None
    target = checked_link(parse_part(package.read("_rels/.rels")), "officeDocument")
    return part_path("", target)


def snapshot(data: bytes, main: str | None = None) -> tuple[Fields, dict[str, bytes]]:
    """Read body and related fields, retaining shared definitions for lazy comparison."""
    with ZipFile(BytesIO(data)) as package:
        return _read(package, main or _main(package) or "word/document.xml")[:2]


def compare_fields(
    original: bytes, candidate: bytes, main: str | None = None
) -> tuple[Fields, Fields]:
    """Read both packages. A part whose bytes are the same in both has no field of its own."""
    with ZipFile(BytesIO(original)) as old, ZipFile(BytesIO(candidate)) as new:
        if main is None:
            linked = _main(old)
            if linked != _main(new):
                raise ValueError("The Word document relationship changed.")
            # Legacy body-only comparisons can omit both package relationships.
            main = linked or "word/document.xml"
        before, shared, seen, root = _read(old, main)
        after, saved, seen_after, new_root = _read(new, main)
        left, right = remainder(old, new, main, seen | seen_after, (root, new_root))
    before.update(left)
    after.update(right)
    # One that was already broken is no news, and deleting it is not a change to report.
    for key in [key for key in before if key.startswith("split bookmark ")]:
        del before[key]
        after.pop(key, None)
    # Styles can dwarf the document body. Parse individual definitions only
    # if the shared part changed, including a part being added or dropped.
    for kind in shared.keys() | saved.keys():
        if shared.get(kind) == saved.get(kind) or same_xml(shared.get(kind), saved.get(kind)):
            continue
        for fields, parts in ((before, shared), (after, saved)):
            if kind in parts:
                definitions = _definitions(parts[kind])
                fields[kind + " defaults"] = definitions.pop("defaults")
                fields.update(definitions)
    return before, after
