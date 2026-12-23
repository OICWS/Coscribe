"""Resolve package part names without opening any external target."""

from __future__ import annotations

import zipfile
from collections.abc import Iterator, Mapping

NAMESPACE = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_RELATIONSHIP = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"


class Members(Mapping[str, bytes]):
    """An open package as `{part name: bytes}`, read only where it is asked for."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        self._names = set(archive.namelist())

    def __getitem__(self, name: str) -> bytes:
        return self._archive.read(name)

    def __contains__(self, name: object) -> bool:
        return name in self._names

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


def sheet_parts(entries: dict[str, bytes]) -> dict[str, str]:
    """`{sheet name: "xl/worksheets/sheetN.xml"}` through the workbook's relationships: the
    part names need not follow the sheet order."""
    from lxml import etree

    workbook = etree.fromstring(entries["xl/workbook.xml"])
    rels = etree.fromstring(entries["xl/_rels/workbook.xml.rels"])
    targets = {rel.get("Id"): rel.get("Target") for rel in rels.iter(_RELATIONSHIP)}
    parts: dict[str, str] = {}
    for sheet in workbook.iter(f"{NAMESPACE}sheet"):
        name, target = sheet.get("name"), targets.get(sheet.get(REL_ID))
        if name and target:
            # A target is absolute from the package root or relative to xl/; files use both.
            parts[name] = target[1:] if target.startswith("/") else f"xl/{target}"
    return parts


def rels_path(part: str) -> str:
    folder, _, name = part.rpartition("/")
    return f"{folder}/_rels/{name}.rels"


def resolve_part(part: str, target: str) -> str:
    if target.startswith("/"):
        return target[1:]
    folder = part.rpartition("/")[0].split("/")
    for piece in target.split("/"):
        if piece == "..":
            folder.pop()
        elif piece != ".":
            folder.append(piece)
    return "/".join(folder)
