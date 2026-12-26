"""Resolve package part names without opening any external target."""

from __future__ import annotations

import zipfile
from collections.abc import Iterator, Mapping
from typing import Any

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
            parts[name] = resolve_part("xl/workbook.xml", target)
    return parts


def located_cells(sheet: Any) -> Iterator[tuple[str, Any]]:
    """Each cell of a worksheet's XML with its address, also where the file leaves it out: such
    a cell follows the one before it."""
    from openpyxl.utils.cell import column_index_from_string as index_of
    from openpyxl.utils.cell import coordinate_from_string, get_column_letter

    number = 0
    for row in sheet.iterfind(f"{NAMESPACE}sheetData/{NAMESPACE}row"):
        number = int(float(row.get("r"))) if row.get("r") else number + 1
        last, further = "", 0
        for cell in row.iterfind(f"{NAMESPACE}c"):
            if address := cell.get("r"):
                last, further = address, 0
            else:
                further += 1
                column = index_of(coordinate_from_string(last)[0]) if last else 0
                address = f"{get_column_letter(column + further)}{number}"
            yield address, cell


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
