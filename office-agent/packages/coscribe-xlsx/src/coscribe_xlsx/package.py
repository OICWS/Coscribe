"""Resolve the exact worksheet and cell identities before a library can normalize them."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from zipfile import ZipFile

from .blocks import split_cell
from .cell_styles import PART as STYLES
from .opening import open_workbook
from .parts import NAMESPACE as S
from .parts import REL_ID, rels_path, resolve_part

MAX_XLSX_BYTES = 64 * 1024 * 1024
_MAX_CELLS = 250_000
# A tiny follower can repeat a long master many times beyond the unzipped size.
_MAX_SHARED_BYTES = 100 * 1024 * 1024
_BOOK = "xl/workbook.xml"
_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_LINKS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml."
_CHART = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
_X14 = "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}"
_XM = "{http://schemas.microsoft.com/office/excel/2006/main}"
_FORBIDDEN = (
    "digital-signature",
    "vbaproject",
    "macroenabled",
    "macrosheet",
    "pivot",
    "externallink",
    "querytable",
    "connections",
    "slicercache",
    "timelinecache",
    "chartex",
    "sheetmetadata",
)


class EditRefused(ValueError):
    """Safe to report to callers without quoting file contents or parser errors."""


class StaleRevision(EditRefused):
    """The inspected bytes or the exact old value no longer match."""


def xml(data: bytes) -> Any:
    from lxml import etree

    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise EditRefused("XML document type declarations are unsupported.")
    return root


def entries_of(data: bytes) -> dict[str, bytes]:
    if len(data) > MAX_XLSX_BYTES:
        raise EditRefused("The Excel file exceeds 64 MiB.")
    with ZipFile(BytesIO(data)) as archive:
        if archive.comment:
            raise EditRefused("An Excel package with an archive comment is unsupported.")
        names = {n.casefold() for n in archive.namelist()}
        if len(names) != len(archive.infolist()):
            raise EditRefused("Duplicate Excel package parts.")
        if len(names) > 10_000 or sum(i.file_size for i in archive.infolist()) > 100 * 1024 * 1024:
            raise EditRefused("The expanded workbook exceeds 100 MiB or 10,000 parts.")
        if any(re.search(r"(?:^|/)\.{1,2}(?:/|$)|[\\%]|^/|//", n) for n in names):
            raise EditRefused("Ambiguous Excel package part names.")
        if any(n.startswith("_xmlsignatures/") or n.endswith("vbaproject.bin") for n in names):
            raise EditRefused("Signed or macro-enabled Excel files are read-only.")
        return {name: archive.read(name) for name in archive.namelist()}


def _types(entries: dict[str, bytes]) -> dict[str, str]:
    manifest = xml(entries["[Content_Types].xml"])
    if manifest.tag != _TYPES + "Types":
        raise EditRefused("Invalid Excel content types.")
    defaults: dict[str, str] = {}
    overrides: dict[str, str] = {}
    for node in manifest.iterchildren("{*}*"):
        kind = node.get("ContentType", "")
        if not kind:
            raise EditRefused("Missing Excel content type.")
        if any(marker in kind.lower() for marker in _FORBIDDEN):
            raise EditRefused("Signed, macro-enabled, connected or unsupported cached Excel parts.")
        if node.tag == _TYPES + "Default":
            extension = node.get("Extension", "").casefold()
            if not extension or extension in defaults:
                raise EditRefused("Missing or ambiguous default Excel content type.")
            defaults[extension] = kind
        elif node.tag == _TYPES + "Override":
            name = node.get("PartName", "")
            part = name.removeprefix("/")
            if not name.startswith("/") or part in overrides or part not in entries:
                raise EditRefused("Missing or ambiguous Excel content type target.")
            overrides[part] = kind
        else:
            raise EditRefused("Unknown Excel content type declaration.")
    # Excel can make the workbook the default type of .xml and override every
    # other XML part. Count effective workbook parts, not just declarations.
    types = {}
    for part in entries:
        if part == "[Content_Types].xml" or part.endswith("/"):
            continue
        extension = part.rsplit("/", 1)[-1].rpartition(".")[2].casefold()
        kind = overrides.get(part, defaults.get(extension))
        if not kind:
            raise EditRefused("An Excel package part has no content type.")
        types[part] = kind
    if (
        types.get(_BOOK) != _TYPE + "sheet.main+xml"
        or list(types.values()).count(types[_BOOK]) != 1
    ):
        raise EditRefused("Expected one .xlsx workbook content type.")
    return types


def _links(entries: dict[str, bytes], owner: str) -> dict[str, tuple[str, str]]:
    links = xml(entries[rels_path(owner) if owner else "_rels/.rels"])
    if links.tag != _LINKS + "Relationships":
        raise EditRefused("Invalid Excel relationships.")
    result: dict[str, tuple[str, str]] = {}
    for rel in links.iterchildren("{*}*"):
        identity = rel.get("Id")
        target = rel.get("Target", "")
        if not identity or identity in result or rel.tag != _LINKS + "Relationship":
            raise EditRefused("Missing or duplicate Excel relationship IDs.")
        if rel.get("TargetMode", "Internal") != "Internal":
            raise EditRefused("External workbook relationships are unsupported.")
        part = resolve_part(owner, target) if owner else target.removeprefix("/")
        if part not in entries:
            raise EditRefused("A linked workbook part is missing.")
        result[identity] = rel.get("Type"), part
    return result


def _cell_tables(
    entries: dict[str, bytes], types: dict[str, str], links: dict[str, tuple[str, str]]
) -> int:
    # The reader gets number formats from the standard path. It must be the
    # same style table an application following the relationship would use.
    styles = [part for part, kind in types.items() if kind == _TYPE + "styles+xml"]
    style_links = [(kind, part) for kind, part in links.values() if kind.endswith("/styles")]
    if styles or style_links or STYLES in entries:
        if (
            styles != [STYLES]
            or style_links != [(_REL + "styles", STYLES)]
            or xml(entries[STYLES]).tag != S + "styleSheet"
        ):
            raise EditRefused("Missing, unsupported or ambiguous Excel style table.")
    # The value reader follows the content type. The rich-text comparison follows
    # the workbook relationship. A disagreement could turn formatted text into a scalar.
    tables = [part for part, kind in types.items() if kind == _TYPE + "sharedStrings+xml"]
    linked = [(kind, part) for kind, part in links.values() if kind.endswith("/sharedStrings")]
    if not tables and not linked:
        return 0
    if len(tables) != 1 or linked != [(_REL + "sharedStrings", tables[0])]:
        raise EditRefused("Missing or ambiguous shared string table.")
    root = xml(entries[tables[0]])
    if root.tag != S + "sst" or any(item.tag != S + "si" for item in root):
        raise EditRefused("Unsupported Excel shared string table.")
    return len(root)


def _sheets(entries: dict[str, bytes], types: dict[str, str]) -> tuple[dict[str, str], int]:
    main = [
        (kind, part)
        for kind, part in _links(entries, "").values()
        if kind.rsplit("/", 1)[-1] == "officeDocument"
    ]
    if main != [(_REL + "officeDocument", _BOOK)]:
        raise EditRefused("Missing, unsupported or ambiguous Excel workbook link.")
    book = xml(entries[_BOOK])
    if book.tag != S + "workbook" or len(book.findall(S + "sheets")) != 1:
        raise EditRefused("Expected one Excel worksheet list.")
    # All workbook locks default to false. openpyxl emits an empty element for a
    # new unlocked book. Any protection credentials or lock settings bar editing.
    if next(book.iter(S + "fileSharing"), None) is not None or any(
        node.attrib or len(node) for node in book.iter(S + "workbookProtection")
    ):
        raise EditRefused("The Excel workbook is protected or reserved for writing.")
    calc = book.find(S + "calcPr")
    if calc is not None and (
        calc.get("iterate") in ("true", "1")
        or calc.get("fullPrecision") in ("0", "false")
        or calc.get("refMode") == "R1C1"
    ):
        raise EditRefused("Iterative calculation, display precision and R1C1 are unsupported.")
    links = _links(entries, _BOOK)
    seen = set()
    numbers = set()
    parts: dict[str, str] = {}
    for sheet in book.iterfind(S + "sheets/" + S + "sheet"):
        name = sheet.get("name", "")
        number = int(sheet.get("sheetId", "0"))
        kind, part = links.get(sheet.get(REL_ID), ("", ""))
        if (
            not name
            or len(name) > 31
            or name.casefold() in seen
            or number <= 0
            or number in numbers
            or part in parts.values()
        ):
            raise EditRefused("Missing, duplicate or ambiguous worksheet name, ID or part.")
        if kind != _REL + "worksheet" or types.get(part) != _TYPE + "worksheet+xml":
            raise EditRefused("Only linked Excel worksheets are supported.")
        parts[name] = part
        seen.add(name.casefold())
        numbers.add(number)
    if not 1 <= len(parts) <= 256 or len(parts) != len(list(book.iter(S + "sheet"))):
        raise EditRefused("Expected one to 256 unambiguous Excel worksheets.")
    grids = [part for part, kind in types.items() if kind == _TYPE + "worksheet+xml"]
    linked = [part for kind, part in links.values() if kind.endswith("/worksheet")]
    if sorted(grids) != sorted(parts.values()) or sorted(grids) != sorted(linked):
        raise EditRefused("Missing or ambiguous worksheet links.")
    return parts, _cell_tables(entries, types, links)


def _worksheet(root: Any, budget: int, strings: int) -> tuple[dict[str, Any], int]:
    from openpyxl.utils import range_boundaries

    if root.tag != S + "worksheet" or len(root.findall(S + "sheetData")) != 1:
        raise EditRefused("Expected one worksheet data grid.")
    if next(root.iter("{*}sheetProtection", "{*}protectedRanges"), None) is not None:
        raise EditRefused("A worksheet or range is protected.")
    # openpyxl materializes the cells for these ranges even on a sparse sheet.
    for item in root.iter(S + "mergeCell", S + "hyperlink"):
        left, top, right, bottom = range_boundaries(item.get("ref", ""))
        if (
            left is None
            or right is None
            or top is None
            or bottom is None
            or not 1 <= left <= right <= 16384
            or not 1 <= top <= bottom <= 1048576
        ):
            raise EditRefused("Invalid merged area or hyperlink range.")
        budget -= (right - left + 1) * (bottom - top + 1)
    cells = {}
    previous = 0
    for row in root.iterfind(S + "sheetData/" + S + "row"):
        index = int(row.get("r", "0"))
        if not previous < index <= 1_048_576:
            raise EditRefused("Missing, duplicate or unordered worksheet row address.")
        previous = index
        column = 0
        for node in row.iterfind(S + "c"):
            address = node.get("r", "")
            if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}", address):
                raise EditRefused("Missing or invalid worksheet cell address.")
            r, c = split_cell(address)
            if r != index or c <= column:
                raise EditRefused("Duplicate, unordered or ambiguous worksheet cell address.")
            if node.get("t") == "s":
                key = node.findtext(S + "v", "")
                if not re.fullmatch(r"0|[1-9][0-9]{0,7}", key) or int(key) >= strings:
                    raise EditRefused("Missing or ambiguous Excel shared string index.")
            column = c
            cells[address] = node
            budget -= 1
    if budget < 0:
        raise EditRefused("Workbook exceeds the 250,000-cell edit limit.")
    if len(cells) != sum(1 for _ in root.iter(S + "c")):
        raise EditRefused("Ambiguous cells outside the worksheet grid.")
    return cells, budget


def _extended_validations(root: Any) -> list[Any]:
    from openpyxl.worksheet.cell_range import MultiCellRange

    # openpyxl drops Excel's x14 rules when reading. Keep their original target
    # ranges separately so inspection and binding agree even on noncontiguous cells.
    ranges = []
    for ext in root.iter(S + "ext"):
        if (
            ext.get("uri", "").upper() != "{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}"
            or len(ext) != 1
            or ext[0].tag != _X14 + "dataValidations"
            or not len(ext[0])
        ):
            raise EditRefused("The original Excel file has an unsupported worksheet extension.")
        for rule in ext[0]:
            refs = rule.findall(_XM + "sqref")
            if (
                rule.tag != _X14 + "dataValidation"
                or len(refs) != 1
                or not (refs[0].text or "").strip()
            ):
                raise EditRefused("Cannot locate an extended Excel input validation rule.")
            try:
                ranges.append(MultiCellRange(refs[0].text))
            except (TypeError, ValueError) as error:
                raise EditRefused("Invalid extended Excel validation range.") from error
    return ranges


def _ordinary_member(cell: Any, expected: str, location: str) -> None:
    formulas = cell.findall(S + "f") if cell is not None else []
    if len(formulas) != 1 or formulas[0].get("t", "normal") != "normal" or len(formulas[0]):
        raise EditRefused(f"{location} Expected one ordinary formula inside the shared range.")
    if formulas[0].text != expected:
        raise EditRefused(f"{location} Ordinary formula differs from the translated master.")


def _shared_group(
    sheet: str, members: list[tuple[str, Any]], cells: dict[str, Any], ordinary: set[str]
) -> Iterator[tuple[str, str]]:
    from openpyxl.formula.translate import Translator
    from openpyxl.utils import get_column_letter

    origin, master = members[0]
    error = f"Formula unverified at {sheet}!{origin}."
    ref = master.get("ref", "")
    first, sep, last = ref.partition(":")
    try:
        top, left = split_cell(first)
        bottom, right = split_cell(last if sep else first)
    except ValueError as exc:
        raise EditRefused(f"{error} Invalid shared formula range.") from exc
    if (
        any(c.isspace() for c in ref)
        or split_cell(origin) != (top, left)
        or top > bottom
        or left > right
    ):
        raise EditRefused(f"{error} Invalid shared formula range or master position.")
    for at, formula in members[1:]:
        row, col = split_cell(at)
        if formula.text or "ref" in formula.attrib:
            raise EditRefused(
                f"Formula unverified at {sheet}!{at}. Duplicate shared formula master."
            )
        if not (top <= row <= bottom and left <= col <= right):
            raise EditRefused(f"Formula unverified at {sheet}!{at}. Outside shared formula range.")
    area = (bottom - top + 1) * (right - left + 1)
    if area > len(cells):
        raise EditRefused(f"{error} Incomplete shared formula range.")
    yield origin, master.text
    at = origin
    try:
        translator = Translator("=" + master.text, origin=origin)
        for at, _ in members[1:]:
            yield at, translator.translate_formula(at).removeprefix("=")
        if len(members) == area:
            return

        # Tokenization can collapse spaces. A match after that loss is not exact.
        if translator.translate_formula(origin) != "=" + master.text:
            raise EditRefused(f"{error} Cannot translate the master without changing its text.")

        # Excel sometimes stores a translated formula as an ordinary cell inside ref.
        # Each such address can complete only one group, even in crossing rectangles.
        shared = {key for key, _ in members}
        for row in range(top, bottom + 1):
            for col in range(left, right + 1):
                at = f"{get_column_letter(col)}{row}"
                if at in shared:
                    continue
                location = f"{error} Cannot verify shared formula range at {sheet}!{at}."
                if at in ordinary:
                    raise EditRefused(f"{location} Overlapping shared ranges.")
                expected = translator.translate_formula(at).removeprefix("=")
                _ordinary_member(cells.get(at), expected, location)
                ordinary.add(at)
                yield at, expected
    except EditRefused:
        raise
    except Exception as exc:
        raise EditRefused(
            f"Formula unverified at {sheet}!{at}. Cannot translate shared formula."
        ) from exc


def _shared_formulas(
    sheet: str, root: Any, cells: dict[str, Any], budget: int
) -> tuple[dict[str, str], int, set[str]]:
    """Translate the original formulas for the numeric check without changing any XML."""
    # openpyxl groups by si within a worksheet, but does not check ref or
    # reject a second master. The physical grid is already in row and column order.
    groups: dict[str, list[tuple[str, Any]]] = {}
    for formula in root.iter(S + "f"):
        if formula.get("t") != "shared" or formula.getparent().tag != S + "c":
            continue
        at = formula.getparent().get("r")
        if len(formula):
            raise EditRefused(f"Formula unverified at {sheet}!{at}. Markup in a shared formula.")
        index = formula.get("si", "")
        if not re.fullmatch(r"0|[1-9][0-9]{0,9}", index) or int(index) > 4_294_967_295:
            raise EditRefused(f"Formula unverified at {sheet}!{at}. Invalid shared formula index.")
        if index not in groups and not (formula.text or "").strip():
            raise EditRefused(f"Formula unverified at {sheet}!{at}. Missing shared formula master.")
        groups.setdefault(index, []).append((at, formula))

    ordinary: set[str] = set()
    expanded = {}
    for members in groups.values():
        for at, text in _shared_group(sheet, members, cells, ordinary):
            budget -= len(text.encode("utf-8"))
            if budget < 0:
                raise EditRefused(
                    f"Formula unverified at {sheet}!{at}. Shared formula size limit exceeded."
                )
            # Count all translations, but keep the XML proof keyed only by shared tags.
            if at not in ordinary:
                expanded[at] = text
    return expanded, budget, ordinary


@dataclass
class Source:
    entries: dict[str, bytes]
    parts: dict[str, str]
    cells: dict[str, dict[str, Any]]
    charts: set[str]
    workbook: Any
    extended_validations: dict[str, list[Any]]
    shared: dict[str, dict[str, str]]
    ordinary_members: dict[str, set[str]]


def load_source(data: bytes, *, for_edit: bool = False) -> Source:
    """Cross-check the OPC links and physical grid with the workbook used for binding."""
    try:
        entries = entries_of(data)
        types = _types(entries)
        parts, strings = _sheets(entries, types)
        charts = {n for n, kind in types.items() if kind == _CHART}
        cells = {}
        validations = {}
        shared = {}
        ordinary_members = {}
        budget = _MAX_CELLS
        shared_budget = _MAX_SHARED_BYTES
        for name, part in parts.items():
            sheet = xml(entries[part])
            cells[name], budget = _worksheet(sheet, budget, strings)
            validations[name] = _extended_validations(sheet)
            if for_edit:
                shared[name], shared_budget, ordinary = _shared_formulas(
                    name, sheet, cells[name], shared_budget
                )
                if ordinary:
                    ordinary_members[name] = ordinary
        for n, raw in entries.items():
            if not n.endswith((".xml", ".rels", ".vml")) or n in parts.values():
                continue
            root = xml(raw)
            if str(root.tag).endswith("}chartSpace") and n not in charts:
                raise EditRefused("A chart cache has an unknown part type.")
        workbook = open_workbook(BytesIO(data))
        if workbook.sheetnames != list(parts):
            raise EditRefused("Excel worksheet names or order are ambiguous.")
        return Source(
            entries, parts, cells, charts, workbook, validations, shared, ordinary_members
        )
    except EditRefused:
        raise
    except Exception as error:
        raise EditRefused(
            "Cannot read the Excel package. Check its format or encryption."
        ) from error
