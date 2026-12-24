"""What an edit did not name, put back into the rebuilt workbook from the file it came from.

openpyxl writes every part again. It rounds a number to 16 digits and a moment to a millisecond,
and leaves out what it does not know of a chart or a check box. The rebuild therefore takes only
the edit from openpyxl: an untouched number, chart or set of check boxes comes from the file."""

from __future__ import annotations

import logging
import re
import zipfile
from copy import deepcopy
from math import isfinite
from pathlib import Path
from typing import Any

from coscribe_xlsx import chart_places
from coscribe_xlsx.parts import NAMESPACE, REL_ID, rels_path, resolve_part, sheet_parts

from .affected import Cell, Reached, References, Unsupported
from .chart_caches import refresh

logger = logging.getLogger(__name__)

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_SHARED = "xl/sharedStrings.xml"
# (sheet, address) of a chart, or (sheet, cell address).
Places = set[tuple[str, str]]


def _xml(root: Any) -> bytes:
    from lxml import etree

    return bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True))


def _rounded(value: Any) -> bool:
    """Whether openpyxl writes another number than this one."""
    from openpyxl.compat import safe_string

    if type(value) is int:
        return abs(value) >= 10**16 and float(safe_string(value)) != value
    return type(value) is float and isfinite(value) and float(safe_string(value)) != value


def rounded_numbers(workbook: Any) -> dict[str, dict[str, str]]:
    """The numbers of each sheet that openpyxl would round, with all their digits."""
    return {
        sheet.title: {
            cell.coordinate: repr(cell.value)
            for cell in sheet._cells.values()
            if _rounded(cell.value)
        }
        for sheet in workbook.worksheets
    }


def put_numbers(entries: dict[str, bytes], numbers: dict[str, dict[str, str]]) -> None:
    """Before the workbook is calculated, because a formula can tell the difference."""
    from lxml import etree

    parts = sheet_parts(entries)
    for name, exact in numbers.items():
        if not exact:
            continue
        root = etree.fromstring(entries[parts[name]])
        nodes = _nodes(root)
        for address, raw in exact.items():
            node = nodes[address]
            node.attrib.pop("t", None)
            node.find(NAMESPACE + "v").text = raw
        entries[parts[name]] = _xml(root)


def _nodes(root: Any) -> dict[str, Any]:
    return {node.get("r", ""): node for node in root.iter(NAMESPACE + "c")}


class Original:
    """The file as it was opened, with the openpyxl sheet each of its sheets became."""

    def __init__(self, path: Path, workbook: Any) -> None:
        with zipfile.ZipFile(path) as archive:
            self.entries = {name: archive.read(name) for name in archive.namelist()}
        self.parts = sheet_parts(self.entries)
        self._sheets = [(sheet, sheet.title) for sheet in workbook._sheets]
        self._numbers = {sheet.title: self._inexact(sheet) for sheet in workbook.worksheets}

    def _inexact(self, sheet: Any) -> dict[str, tuple[str, tuple[str, Any]]]:
        """Each number openpyxl would write differently, as the file has it and as it was read."""
        from lxml import etree

        # A moment is read to the millisecond, and one Excel cannot show is read as an error.
        doubtful = {
            cell.coordinate: (cell.data_type, cell.value)
            for cell in sheet._cells.values()
            if cell.data_type in ("d", "e") or _rounded(cell.value)
        }
        if not doubtful:
            return {}
        found = {}
        nodes = _nodes(etree.fromstring(self.entries[self.parts[sheet.title]]))
        for address, read in doubtful.items():
            node = nodes.get(address)
            if node is None or node.get("t", "n") != "n" or node.find(NAMESPACE + "f") is not None:
                continue
            if raw := node.findtext(NAMESPACE + "v"):
                found[address] = raw, read
        return found

    def titles(self, workbook: Any) -> dict[str, str]:
        """The present name of each original sheet that is still there."""
        present = {id(sheet) for sheet in workbook._sheets}
        return {was: sheet.title for sheet, was in self._sheets if id(sheet) in present}

    def numbers(self, workbook: Any, written: Places) -> dict[str, dict[str, str]]:
        """The numbers that nobody wrote, as the file has them, by the present name of a sheet."""
        return {
            name: {
                address: raw
                for address, (raw, read) in self._numbers.get(was, {}).items()
                if (name, address) not in written
                and (workbook[name][address].data_type, workbook[name][address].value) == read
            }
            for was, name in self.titles(workbook).items()
        }

    def controls(self, sheet: str, entries: dict[str, bytes], name: str) -> None:
        """The check boxes of `sheet` with their drawing, on the rebuilt sheet `name`."""
        from lxml import etree

        source_part, part = self.parts[sheet], sheet_parts(entries)[name]
        source, root = etree.fromstring(self.entries[source_part]), etree.fromstring(entries[part])
        if root.find(NAMESPACE + "legacyDrawing") is not None:
            raise ValueError(
                f"sheet {name!r} has comments; its check boxes cannot stay beside them"
            )
        links = _links(entries, part)
        targets = {rel.get("Id"): rel for rel in _links(self.entries, source_part)}
        for node in source:
            if node.tag != NAMESPACE + "legacyDrawing" and (
                node.tag != NAMESPACE + "controls" and node.find(f".//{NAMESPACE}controls") is None
            ):
                continue
            # `Requires` names a prefix, which moves only when it is declared on the element.
            moved = etree.Element(node.tag, dict(node.attrib), nsmap=node.nsmap)
            moved.extend(list(node))
            for item in moved.iter():
                if (rid := item.get(REL_ID)) and rid in targets:
                    rel = targets[rid]
                    target = self._copy(resolve_part(source_part, rel.get("Target", "")), entries)
                    item.set(
                        REL_ID, _relate(links, rel.get("Type"), "../" + target.removeprefix("xl/"))
                    )
            _place(root, moved)
        entries[part] = _xml(root)
        entries[rels_path(part)] = _xml(links)

    def _copy(self, part: str, entries: dict[str, bytes], name: str = "") -> str:
        """Copy a part and what it links to. Returns the name it has now."""
        name = name or _free(part, self.entries[part], entries)
        entries[name] = self.entries[part]
        _declare(entries, name, self._type(part))
        if rels_path(part) in self.entries:
            links = _links(self.entries, part)
            for rel in links:
                target = resolve_part(part, rel.get("Target", ""))
                if rel.get("TargetMode") != "External" and target in self.entries:
                    if (now := self._copy(target, entries)) != target:
                        rel.set("Target", f"/{now}")
            entries[rels_path(name)] = _xml(links)
        return name

    def _type(self, part: str) -> tuple[str, str]:
        from lxml import etree

        kinds = etree.fromstring(self.entries["[Content_Types].xml"])
        for kind in kinds.iter(_TYPES + "Override"):
            if kind.get("PartName") == f"/{part}":
                return "Override", kind.get("ContentType")
        extension = part.rpartition(".")[2].lower()
        for kind in kinds.iter(_TYPES + "Default"):
            if kind.get("Extension", "").lower() == extension:
                return "Default", kind.get("ContentType")
        return "", ""

    def charts(self, path: Path, workbook: Any, edited: Places) -> None:
        """Every chart the edit left alone, with new points only where its cells changed."""
        places = {
            (was, at, place): part
            for was, sheet in self.parts.items()
            for at, place, part in chart_places(self.entries, sheet)
        }
        if not places:
            return
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            entries = {info.filename: archive.read(info) for info in infos}
        parts = sheet_parts(entries)
        cells = _Cells(self, entries, parts, self.titles(workbook))
        references = References(workbook)
        for was, name in self.titles(workbook).items():
            for at, place, part in chart_places(entries, parts[name]):
                source = places.get((was, at, place))
                if source is None or (name, at) in edited:
                    continue
                self._chart(source, part, entries, references, cells)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for info in infos:
                archive.writestr(info, entries.pop(info.filename))
            for name, data in entries.items():
                archive.writestr(name, data)

    def _chart(
        self,
        source: str,
        part: str,
        entries: dict[str, bytes],
        references: References,
        cells: _Cells,
    ) -> None:
        from lxml import etree

        root = etree.fromstring(self.entries[source])
        try:
            new = refresh(root, references, cells.changed, cells.node)
        except Unsupported as reason:
            # The rebuilt chart has points for these cells, without the formats of the numbers.
            logger.info("Keeping the rebuilt %s for %s", part, reason)
            rebuilt = etree.fromstring(entries[part])
            _keep_formats(root, rebuilt)
            entries[part] = _xml(rebuilt)
            return
        new |= _take_points(root, etree.fromstring(entries[part]))
        self._copy(source, entries, part)
        if new:
            entries[part] = _xml(root)


class _Cells:
    """The cells that show something else than before, for the sheets the charts read."""

    def __init__(
        self,
        original: Original,
        entries: dict[str, bytes],
        parts: dict[str, str],
        titles: dict[str, str],
    ) -> None:
        from lxml import etree

        now = {}
        changed: set[Cell] = set()
        came_from = {name: was for was, name in titles.items()}
        old_texts, new_texts = _texts(original.entries), _texts(entries)
        for name, part in parts.items():
            now[name] = _nodes(etree.fromstring(entries[part]))
            before = {}
            if name in came_from:
                source = original.entries[original.parts[came_from[name]]]
                before = _nodes(etree.fromstring(source))
            for address in before.keys() | now[name].keys():
                old, new = before.get(address), now[name].get(address)
                if _shown(old, old_texts) != _shown(new, new_texts):
                    changed.add((name, *_position(address)))
        self._nodes = now
        self.changed = Reached(changed)

    def node(self, cell: Cell) -> Any:
        from openpyxl.utils import get_column_letter

        return self._nodes[cell[0]].get(f"{get_column_letter(cell[2])}{cell[1]}")


def _position(address: str) -> tuple[int, int]:
    from openpyxl.utils.cell import coordinate_to_tuple

    return coordinate_to_tuple(address)


def _texts(entries: dict[str, bytes]) -> list[str]:
    from lxml import etree

    if _SHARED not in entries:
        return []
    return [
        "".join(t.text or "" for t in item.iterfind(f"{NAMESPACE}t"))
        + "".join(t.text or "" for t in item.iterfind(f"{NAMESPACE}r/{NAMESPACE}t"))
        for item in etree.fromstring(entries[_SHARED])
    ]


def _shown(node: Any, texts: list[str]) -> Any:
    if node is None:
        return None
    kind, value = node.get("t", "n"), node.findtext(NAMESPACE + "v")
    if kind == "inlineStr":
        return "".join(
            t.text or ""
            for t in node.iter(NAMESPACE + "t")
            if not t.getparent().tag.endswith("rPh")
        )
    if not value:
        return None
    if kind == "s":
        return texts[int(value)]
    return float(value) if kind == "n" else value


def _links(entries: dict[str, bytes], part: str) -> Any:
    from lxml import etree

    data = entries.get(rels_path(part))
    return (
        etree.fromstring(data)
        if data
        else etree.Element(_PKG + "Relationships", nsmap={None: _PKG[1:-1]})
    )


def _relate(links: Any, kind: str, target: str) -> str:
    from lxml import etree

    taken = {rel.get("Id") for rel in links}
    number = next(n for n in range(1, len(taken) + 2) if f"rId{n}" not in taken)
    etree.SubElement(links, _PKG + "Relationship", Id=f"rId{number}", Type=kind, Target=target)
    return f"rId{number}"


def _free(part: str, data: bytes, entries: dict[str, bytes]) -> str:
    """The part's own name, or the next number where the rebuilt file uses it for another part."""
    if part not in entries:
        return part
    match = re.fullmatch(r"(.*?)\d*(\.\w+)", part)
    stem, suffix = match.groups() if match else (part, "")
    number = 1
    while f"{stem}{number}{suffix}" in entries:
        number += 1
    return f"{stem}{number}{suffix}"


def _declare(entries: dict[str, bytes], part: str, kind: tuple[str, str]) -> None:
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
    entries["[Content_Types].xml"] = _xml(types)


def _place(root: Any, element: Any) -> None:
    """Where the worksheet schema has the old-style drawing and, after it, the controls."""
    from .form_controls import place_controls, place_drawing

    old_style = element.tag == NAMESPACE + "legacyDrawing"
    (place_drawing if old_style else place_controls)(root, element)


def _take_points(root: Any, rebuilt: Any) -> bool:
    """Points that another program left out or left behind. The rebuilt chart has them right."""
    kinds = {_C + "numRef": _C + "numCache", _C + "strRef": _C + "strCache"}
    known = {
        ref.findtext(_C + "f"): ref
        for kind, cache in kinds.items()
        for ref in rebuilt.iter(kind)
        if ref.find(cache) is not None
    }
    taken = False
    for kind, name in kinds.items():
        for ref in list(root.iter(kind)):
            new, cache = known.get(ref.findtext(_C + "f")), ref.find(name)
            if new is None:
                continue
            if cache is None:
                # Labels can stand in the file as numbers. The rebuilt chart says what they are.
                ref.getparent().replace(ref, deepcopy(new))
                taken = True
            # A label is shown in the format of its cell, which the rebuilt chart does not do.
            elif new.tag == ref.tag == _C + "numRef" and ref.getparent().tag != _C + "cat":
                points = new.find(name)
                if _values(points) != _values(cache):
                    for node in cache.findall(_C + "ptCount") + cache.findall(_C + "pt"):
                        cache.remove(node)
                    for node in reversed(
                        points.findall(_C + "ptCount") + points.findall(_C + "pt")
                    ):
                        code = cache.find(_C + "formatCode")
                        cache.insert(0 if code is None else 1, deepcopy(node))
                    taken = True
    return taken


def _values(cache: Any) -> tuple[Any, ...]:
    # Excel writes `#N/A` for a cell without a number, where openpyxl leaves a gap.
    points = {
        p.get("idx"): float(p.findtext(_C + "v"))
        for p in cache.findall(_C + "pt")
        if not p.findtext(_C + "v", "#").startswith("#")
    }
    count = cache.find(_C + "ptCount")
    return None if count is None else count.get("val"), points


def _keep_formats(source: Any, rebuilt: Any) -> None:
    from lxml import etree

    formats = {
        ref.findtext(_C + "f"): ref.findtext(f"{_C}numCache/{_C}formatCode")
        for ref in source.iter(_C + "numRef")
    }
    for ref in rebuilt.iter(_C + "numRef"):
        cache, code = ref.find(_C + "numCache"), formats.get(ref.findtext(_C + "f"))
        if code and cache is not None and cache.find(_C + "formatCode") is None:
            node = etree.Element(_C + "formatCode")
            node.text = code
            cache.insert(0, node)
