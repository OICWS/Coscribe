"""Resolve package part names without opening any external target."""

NAMESPACE = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_RELATIONSHIP = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"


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
