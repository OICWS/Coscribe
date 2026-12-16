"""Count original Office units that survived an edit, independently of task correctness."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .tasks import Task

Units = Counter[tuple[str, str]]


def _xml(node: Any) -> str:
    # Ignore prefixes, attribute order and indentation, but preserve run whitespace.
    record = (
        node.tag,
        sorted(node.attrib.items()),
        node.text if not len(node) else None,
        tuple(_xml(child) for child in node),
    )
    return hashlib.sha256(repr(record).encode()).hexdigest()


def _word(archive: ZipFile, scope: list[str]) -> Units:
    units: Units = Counter()
    body = ET.fromstring(archive.read("word/document.xml"))
    for paragraph in body.iterfind(".//{*}p"):
        text = "".join(t.text or "" for t in paragraph.iterfind(".//{*}t"))
        if "body:*" not in scope and not any(token in text for token in scope):
            units["paragraph with runs", _xml(paragraph)] += 1
    for section in body.iterfind(".//{*}sectPr"):
        units["section", _xml(section)] += 1
    for name in archive.namelist():
        if name.startswith(("word/header", "word/footer")) and name.endswith(".xml"):
            units[name, _xml(ET.fromstring(archive.read(name)))] += 1
        if name in {"word/styles.xml", "word/numbering.xml"}:
            for node in ET.fromstring(archive.read(name)):
                units[name, _xml(node)] += 1
    return units


def _excel(path: Path, scope: list[str]) -> Units:
    from openpyxl import load_workbook
    from openpyxl.worksheet.cell_range import CellRange

    book = load_workbook(path, data_only=False)
    ranges = [CellRange(item) for item in scope]
    units: Units = Counter()
    for sheet in book.worksheets:
        prefix = sheet.title + "!"
        units[prefix, sheet.sheet_state] += 1
        editable = [r for r in ranges if r.title == sheet.title]
        # Sparse sheets can have a formatted last row far below their data.
        for cell in sheet._cells.values():
            if any(cell.coordinate in region for region in editable):
                continue
            if cell.value is not None or cell.has_style:
                key = prefix + cell.coordinate
                units[key, repr((cell.data_type, cell.value))] += 1
                style = (cell.font, cell.fill, cell.border, cell.alignment, cell.protection)
                units[
                    key + " style", repr((cell.number_format, [_xml(s.to_tree()) for s in style]))
                ] += 1
        for rule in sheet.data_validations.dataValidation:
            units[prefix + "validation", _xml(rule.to_tree())] += 1
        for group in sheet.conditional_formatting:
            for rule in group.rules:
                units[prefix + str(group.sqref), _xml(rule.to_tree())] += 1
        for name in sheet.defined_names.values():
            units[prefix + name.name, _xml(name.to_tree())] += 1
    for name in book.defined_names.values():
        units["name " + name.name, _xml(name.to_tree())] += 1
    return units


def _slides(archive: ZipFile, scope: list[str]) -> Units:
    units: Units = Counter()
    redesign = "appearance:*" in scope
    for name in archive.namelist():
        if not name.endswith(".xml"):
            continue
        if name.startswith(("ppt/slideLayouts/", "ppt/slideMasters/", "ppt/theme/")):
            if not redesign and not ("theme:*" in scope and name.startswith("ppt/theme/")):
                units[name, _xml(ET.fromstring(archive.read(name)))] += 1
        if not name.startswith("ppt/slides/slide"):
            continue
        slide = ET.fromstring(archive.read(name))
        tree = slide.find(".//{*}spTree")
        if tree is None:
            continue
        if not redesign:
            content = slide.find("{*}cSld")
            assert content is not None
            content.remove(tree)
            units[name, _xml(slide)] += 1
        # Groups can mix editable and protected shapes. Keep the group transform separately.
        shapes = list(tree)
        for shape in shapes:
            if shape.tag.endswith("}grpSp"):
                for child in list(shape):
                    if child.find("./*/{*}cNvPr") is not None:
                        shapes.append(child)
                        shape.remove(child)
            info = shape.find("./*/{*}cNvPr")
            if info is None:
                continue
            words = [t.text or "" for t in shape.iterfind(".//{*}t")]
            if redesign:
                units.update(("slide text", word) for word in words)
                continue
            label = info.get("name", "")
            if any(token in "".join(words) or token in label for token in scope):
                continue
            units[name + "#" + info.get("id", ""), _xml(shape)] += 1
    return units


def _units(path: Path, kind: str, scope: list[str]) -> Units:
    with ZipFile(path) as archive:
        units = (
            _excel(path, scope)
            if kind == "xlsx"
            else (_word if kind == "docx" else _slides)(archive, scope)
        )
        for name in archive.namelist():
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                # openpyxl drops extension features such as the Plan task's sparklines.
                for ext in ET.fromstring(archive.read(name)).iterfind(".//{*}extLst"):
                    units[name + " extensions", _xml(ext)] += 1
            if (
                name.startswith(
                    (
                        "customXml/",
                        "word/comments",
                        "xl/comments",
                        "ppt/comments",
                        "xl/threadedComments/",
                    )
                )
                or "/media/" in name
                or "/charts/" in name
            ):
                units[name, hashlib.sha256(archive.read(name)).hexdigest()] += 1
    return units


def preservation(task: Task, result: Path | None) -> dict[str, Any]:
    """Only original units form the denominator. Additions cannot offset missing duplicates."""
    original = task.expect.original
    if not original:
        return {}
    try:
        source = next(p for p in task.inputs if p.name == original)
        scope = task.expect.may_change or []
        before = _units(source, task.kind, scope)
        after = (
            _units(result, task.kind, [s for s in scope if s.endswith(":*")])
            if result
            else Counter()
        )
        missing = before - after
        total = before.total()
        kept = total - missing.total()
        changes = Counter[str]()
        for (key, _), count in missing.items():
            changes[key] += count
        return {
            "preservation": {
                "score": kept / total if total else None,
                "kept": kept,
                "checked": total,
                "changed": dict(changes),
            }
        }
    except Exception as exc:  # noqa: BLE001 -- retain the other task findings
        return {"preservation": {"score": 0.0, "error": str(exc)}}
