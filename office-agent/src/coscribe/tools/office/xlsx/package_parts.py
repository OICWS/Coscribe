"""Add parts to a workbook held as `{part name: bytes}`, with their links and content types."""

from __future__ import annotations

import re
from typing import Any

from coscribe_xlsx.parts import rels_path

_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"


def part_xml(root: Any) -> bytes:
    from lxml import etree

    return bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True))


def links_of(entries: dict[str, bytes], part: str) -> Any:
    from lxml import etree

    data = entries.get(rels_path(part))
    return (
        etree.fromstring(data)
        if data
        else etree.Element(_PKG + "Relationships", nsmap={None: _PKG[1:-1]})
    )


def relate(links: Any, kind: str, target: str) -> str:
    from lxml import etree

    taken = {rel.get("Id") for rel in links}
    number = next(n for n in range(1, len(taken) + 2) if f"rId{n}" not in taken)
    etree.SubElement(links, _PKG + "Relationship", Id=f"rId{number}", Type=kind, Target=target)
    return f"rId{number}"


def free_part(part: str, data: bytes, entries: dict[str, bytes]) -> str:
    """The part's own name, or the next number where the rebuilt file uses it for another part."""
    if part not in entries:
        return part
    match = re.fullmatch(r"(.*?)\d*(\.\w+)", part)
    stem, suffix = match.groups() if match else (part, "")
    number = 1
    while f"{stem}{number}{suffix}" in entries:
        number += 1
    return f"{stem}{number}{suffix}"


def declare(entries: dict[str, bytes], part: str, kind: tuple[str, str]) -> None:
    from lxml import etree

    holder, content = kind
    if not content:
        return
    types = etree.fromstring(entries["[Content_Types].xml"])
    key, value = (
        ("PartName", f"/{part}") if holder == "Override" else ("Extension", part.rpartition(".")[2])
    )
    known = [node for node in types.iter(_TYPES + holder) if node.get(key) == value]
    if known:
        return
    node = etree.Element(_TYPES + holder, {key: value, "ContentType": content})
    types.insert(0 if holder == "Default" else len(types), node)
    entries["[Content_Types].xml"] = part_xml(types)
