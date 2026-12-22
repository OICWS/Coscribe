"""Section objects in the card. IDs are local to a slide, independent of stacking order."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator

from coscribe_pptx.section_format import SectionError
from lxml import etree


class AmbiguousObject(SectionError):
    user_message = "Two objects have the same ID. Edit this slide in PowerPoint instead."


class UnsupportedObject(SectionError):
    user_message = "This slide contains an object the editor cannot rebuild. Open it in PowerPoint."


def _objects(parent: etree._Element) -> Iterator[etree._Element]:
    # Match the section parser. Table cells, inline text and SVG internals belong to their box.
    for child in parent:
        if not isinstance(child.tag, str):
            continue
        tag = etree.QName(child).localname
        if tag != "aside":
            yield child
        if tag == "x-stack":
            yield from _objects(child)


def identify(source: str, slide: str) -> tuple[str, list[str]]:
    """Give anonymous objects a repeatable first ID without upgrading the file on open.

    The first accepted edit persists the IDs in the section. After that they travel with
    their elements, including through reordering, style changes and history restore.
    """
    root = etree.fromstring(source.encode(), etree.XMLParser(resolve_entities=False))
    ids, changed = bind_ids(root, slide)
    return (etree.tostring(root, encoding="unicode") if changed else source), ids


def bind_ids(root: etree._Element, slide: str) -> tuple[list[str], bool]:
    """Bind in place so a converter can retain the source owner of each element."""
    ids = []
    changed = False
    for position, element in enumerate(_objects(root)):
        key = element.get("id")
        if not key:
            seed = f"{slide}:{position}:".encode() + etree.tostring(element, with_tail=False)
            key = "obj-" + hashlib.sha256(seed).hexdigest()[:32]
            element.set("id", key)
            changed = True
        ids.append(key)
    if len(set(ids)) != len(ids):
        raise AmbiguousObject()
    return ids, changed


def matches(source: str, original: list[str], removed: list[str]) -> bool:
    """Every old ID must survive or be explicitly deleted. Only inserts get a new UUID."""
    root = etree.fromstring(source.encode(), etree.XMLParser(resolve_entities=False))
    current = [element.get("id", "") for element in _objects(root)]
    kept = set(current)
    deleted = set(removed)
    known = set(original)
    return (
        len(current) == len(kept)
        and len(removed) == len(deleted)
        and known - kept == deleted
        and all(re.fullmatch(r"new-[0-9a-f]{32}", key) for key in kept - known)
    )


def changes(original: str, edited: str, number: int) -> list[str]:
    """Name the objects changed by the submitted section, before the compiler runs."""

    def objects(source: str) -> dict[str, etree._Element]:
        root = etree.fromstring(source.encode(), etree.XMLParser(resolve_entities=False))
        return {item.get("id") or f"#{i}": item for i, item in enumerate(_objects(root), 1)}

    before, after = objects(original), objects(edited)
    fields = []
    for key in sorted(before.keys() | after.keys()):
        a, b = before.get(key), after.get(key)
        if a is None:
            field = "insert"
        elif b is None:
            field = "delete"
        elif etree.tostring(a, method="c14n") == etree.tostring(b, method="c14n"):
            continue
        elif "".join(a.itertext()) != "".join(b.itertext()):
            field = "text"
        else:
            field = "edit"
        fields.append(f"{field} slide {number} object {key}")
    return fields
