"""What the Word fields leave out: every other setting, property and part of the package.

The comparison is closed by default. A part that `fields.py` does not read is compared here under
its own path, so a change nobody modelled is reported rather than called clean. Only differences
in how a program writes the same content, and its own bookkeeping, are left out.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
from collections.abc import Iterator
from typing import Any
from zipfile import ZipFile

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_TYPES = "[Content_Types].xml"

# Editing sessions, spelling progress and file identities. Word writes them again as it likes,
# and `fields.py` reads the switch for even pages.
_BOOKKEEPING = {"rsids", "proofState", "docId", "evenAndOddHeaders"}
# What a program counts or says about itself on every save.
_APP_HOST = {
    *("Application", "AppVersion", "TotalTime", "Pages", "Words", "Characters", "Lines"),
    *("Paragraphs", "CharactersWithSpaces", "HeadingPairs", "TitlesOfParts", "LinksUpToDate"),
    *("SharedDoc", "HyperlinksChanged", "ScaleCrop", "DocSecurity"),
}


def untyped(key: str) -> bool:
    """Whether a field comes from here, for a caller that treats a typed one differently."""
    return "/" in key or key.startswith(("setting ", "document property ", "package links"))


def unlinked(key: str) -> bool:
    """Whether a field is a leftover part that nothing in the document points to."""
    return key.startswith("unlinked part ")


def _local(node: Any) -> str:
    return str(node.tag).rpartition("}")[2]


def _parse(data: bytes) -> Any:
    from lxml import etree

    return etree.fromstring(
        data, parser=etree.XMLParser(resolve_entities=False, remove_blank_text=True)
    )


def same_xml(first: bytes | None, second: bytes | None) -> bool:
    """Whether two parts differ only in their declaration or quotes, which a save rewrites."""
    from lxml import etree

    if first is None or second is None:
        return False
    return bool(etree.tostring(_parse(first)) == etree.tostring(_parse(second)))


def _content(node: Any) -> tuple[Any, ...]:
    attributes = {name: value for name, value in node.attrib.items() if name != _MC + "Ignorable"}
    # A switch is on whether or not it says so.
    if attributes.get(_W + "val") in ("1", "true", "on"):
        del attributes[_W + "val"]
    children = tuple(_content(child) for child in node if isinstance(child.tag, str))
    return node.tag, attributes, node.text, children


def _marks(root: Any) -> set[str]:
    """The namespaces an older Word may skip."""
    return {root.nsmap.get(p, p) for p in root.get(_MC + "Ignorable", "").split()}


def _unmarked(old: Any, new: Any, data: bytes) -> list[str]:
    """Namespaces that lost their mark but are still used. Word refuses to open such a part."""
    lost = _marks(old) - _marks(new)
    prefixes = [(p, uri) for p, uri in new.nsmap.items() if p and uri in lost]
    return sorted(
        uri for p, uri in prefixes if re.search(rb"[<\s]" + re.escape(p.encode()) + rb":", data)
    )


def _put(fields: dict[str, Any], key: str, value: Any) -> None:
    # Some settings, such as a compatibility option, stand there once for each name.
    fields.setdefault(key, []).append(value)


def _part(kind: str, name: str, data: bytes, fields: dict[str, Any]) -> None:
    if not name.endswith((".xml", ".rels", ".vml")):
        fields[name] = hashlib.sha256(data).hexdigest()
        return
    root = _parse(data)
    if kind == "settings":
        for node in root:
            if isinstance(node.tag, str) and _local(node) not in _BOOKKEEPING:
                _put(fields, f"setting {_local(node)}", _content(node))
    elif kind in ("core-properties", "extended-properties"):
        for node in root:
            tag = _local(node)
            if tag == "modified" or (kind == "extended-properties" and tag in _APP_HOST):
                continue
            text = node.text or ""
            # A program can drop or add fractions of a second to the same moment.
            text = text[:19] if tag == "created" else text
            if text.strip() or len(node):
                _put(fields, f"document property {tag}", (text, [_content(c) for c in node]))
    elif name == "_rels/.rels":
        for rel in root:
            target = posixpath.normpath(rel.get("Target", "")).lstrip("/")
            _put(fields, "package links", (rel.get("Type"), target, rel.get("TargetMode")))
        fields["package links"].sort(key=repr)
    else:
        fields[name] = _content(root)


def entries(package: ZipFile, name: str) -> Iterator[Any]:
    """Package metadata can have XML comments between the links or declarations."""
    if name in package.namelist():
        yield from _parse(package.read(name)).iterchildren("*")


def _kinds(package: ZipFile, main: str) -> dict[str, str]:
    """The parts whose children have names of their own, by the relationship that says so."""
    found = {}
    base = posixpath.dirname(main)
    own = posixpath.join(base, "_rels", posixpath.basename(main) + ".rels")
    for rels, folder in (("_rels/.rels", ""), (own, base)):
        for rel in entries(package, rels):
            path = posixpath.normpath(posixpath.join(folder, rel.get("Target", ""))).lstrip("/")
            found[path] = rel.get("Type", "").rpartition("/")[2]
    return found


def _types(package: ZipFile) -> dict[str, str | None]:
    root = list(entries(package, _TYPES))
    default = {n.get("Extension", "").lower(): n.get("ContentType") for n in root}
    named = {n.get("PartName", "").lstrip("/"): n.get("ContentType") for n in root}
    return {
        name: named.get(name) or default.get(name.rpartition(".")[2].lower())
        for name in package.namelist()
    }


def _linked(package: ZipFile) -> set[str]:
    """Every part a reader reaches from the package itself, with its relationships."""
    names = set(package.namelist())
    found: set[str] = set()
    waiting = [""]
    while waiting:
        folder, own = posixpath.split(waiting.pop())
        rels = posixpath.join(folder, "_rels", own + ".rels")
        if rels not in names or rels in found:
            continue
        found.add(rels)
        for rel in entries(package, rels):
            if rel.get("TargetMode") == "External":
                continue
            target = posixpath.join("/", folder, rel.get("Target", ""))
            waiting.append(posixpath.normpath(target).lstrip("/"))
            found.add(waiting[-1])
    return found


def remainder(
    old: ZipFile, new: ZipFile, main: str, seen: set[str], roots: tuple[Any, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The fields of every part that differs and that nobody has read yet."""
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    parts = [
        (package, set(package.namelist()), fields, _kinds(package, main), _types(package))
        for package, fields in ((old, before), (new, after))
    ]
    types = [entry[4] for entry in parts]
    for name in types[0].keys() & types[1].keys() - {_TYPES}:
        if types[0][name] != types[1][name]:
            before[f"content type {name}"], after[f"content type {name}"] = (
                kinds[name] for kinds in types
            )
    for name in sorted(parts[0][1] | parts[1][1]):
        if name == _TYPES or name.endswith("/"):
            continue
        saved = [package.read(name) if name in names else None for package, names, *_ in parts]
        if saved[0] == saved[1]:
            continue
        xml = name.endswith((".xml", ".rels", ".vml"))
        if name not in seen and xml and same_xml(saved[0], saved[1]):
            continue
        if name.endswith(".xml") and saved[0] is not None and saved[1] is not None:
            tops = roots if name == main else [_parse(data or b"") for data in saved]
            if lost := _unmarked(tops[0], tops[1], saved[1]):
                before[f"markup {name}"] = lost
        if None in saved and not any(name in _linked(p) for p, names, *_ in parts if name in names):
            for data, (_, _, fields, *_) in zip(saved, parts, strict=True):
                if data is not None:
                    fields[f"unlinked part {name}"] = hashlib.sha256(data).hexdigest()
            continue
        for data, (_, _, fields, kinds, _) in zip(saved, parts, strict=True):
            if data is not None and name not in seen:
                _part(kinds.get(name, ""), name, data, fields)
    return before, after
