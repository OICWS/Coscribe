"""Excel fields that survive a save, keyed by the object a person can locate (0084)."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

from .calc import _R, sheet_parts
from .column_layout import explicit_width_starts, sheet_spans
from .form_controls import _rels_path, _resolve

# (sheet, field, address). Never grant a whole worksheet part to a cell operation.
Key = tuple[str, str, str]
Fields = dict[Key, Any]


def describe(key: Key) -> str:
    sheet, kind, address = key
    where = f"{sheet}!{address}" if sheet and address else sheet or address
    return f"{kind} {where}"


def _xml(obj: Any) -> bytes:
    from openpyxl.xml.functions import tostring

    return bytes(tostring(obj.to_tree()))


def _cells(sheet: Any, fields: Fields) -> None:
    styles: dict[int, Any] = {}
    name = sheet.title
    for cell in sheet._cells.values():
        if cell.value is None and not (cell.has_style or cell.comment or cell.hyperlink):
            continue
        address = cell.coordinate
        if cell.value is not None:
            value = cell.value
            if cell.data_type == "f" and not isinstance(value, str):
                value = vars(value).copy()
            fields[name, "cell", address] = (cell.data_type, value)
        # Resolve the shared style once. Comparing only s= would miss a changed font.
        if cell.style_id not in styles:
            styles[cell.style_id] = (
                cell.number_format,
                _xml(cell.font),
                _xml(cell.fill),
                _xml(cell.border),
                _xml(cell.alignment),
                _xml(cell.protection),
                cell.quotePrefix,
            )
        if cell.has_style:
            fields[name, "style", address] = styles[cell.style_id]
        if cell.comment:
            fields[name, "note", address] = (cell.comment.text, cell.comment.author)
        if cell.hyperlink:
            fields[name, "link", address] = (cell.hyperlink.target, cell.hyperlink.location)


def _layout(path: Path, sheet: Any, fields: Fields) -> None:
    from openpyxl.utils import get_column_letter

    name = sheet.title
    spans = sheet_spans(sheet, explicit_width_starts(path, name)) if sheet.column_dimensions else []
    for span in spans:
        for index in range(span.min, span.max + 1):
            col = get_column_letter(index)
            if span.width is not None:
                fields[name, "width", col] = span.width
            if any(span.look.values()) or span.style:
                fields[name, "column", col] = (span.look, span.style)
    for row, dimension in sheet.row_dimensions.items():
        fields[name, "row", str(row)] = dict(dimension)
    for area in sheet.merged_cells.ranges:
        fields[name, "merge", str(area)] = True
    fields[name, "layout", ""] = _xml(sheet.sheet_format)
    fields[name, "freeze", ""] = sheet.freeze_panes
    fields[name, "tab_color", ""] = str(sheet.sheet_properties.tabColor)
    fields[name, "print", ""] = (
        _xml(sheet.page_setup),
        _xml(sheet.page_margins),
        sheet.print_title_rows,
        # The sheet is already in the key. Its name changes on rename, the ranges do not.
        tuple(sorted(area.coord for area in sheet._print_area.ranges)),
    )
    fields[name, "visibility", ""] = sheet.sheet_state
    for area in sheet.conditional_formatting:
        for i, rule in enumerate(sheet.conditional_formatting[area], 1):
            fields[name, "rule", f"{area.sqref} #{i}"] = (
                _xml(rule),
                _xml(rule.dxf) if rule.dxf else None,
            )
    for rule in sheet.data_validations.dataValidation:
        fields[name, "validation", str(rule.sqref)] = _xml(rule)


def _links(archive: zipfile.ZipFile, part: str) -> dict[str, str]:
    from lxml import etree

    rels = _rels_path(part)
    if rels not in archive.namelist():
        return {}
    return {
        rel.get("Id"): _resolve(part, rel.get("Target"))
        for rel in etree.fromstring(archive.read(rels))
        if rel.get("TargetMode") != "External"
    }


def _charts(archive: zipfile.ZipFile, part: str, sheet: str, fields: Fields) -> None:
    """Follow worksheet → drawing → chart. File numbers can change when sheets move."""
    from lxml import etree
    from openpyxl.utils import get_column_letter

    for drawing in _links(archive, part).values():
        if not drawing.startswith("xl/drawings/drawing") or not drawing.endswith(".xml"):
            continue
        links = _links(archive, drawing)
        for anchor in etree.fromstring(archive.read(drawing)):
            chart = anchor.find(".//{*}chart")
            if chart is None:
                continue
            col = int(anchor.findtext("{*}from/{*}col", "0")) + 1
            row = int(anchor.findtext("{*}from/{*}row", "0")) + 1
            at = f"{get_column_letter(col)}{row}"
            if (sheet, "chart", at) in fields:
                raise ValueError(f"Several charts at {sheet}!{at}. Choose one chart first.")
            tree = etree.fromstring(archive.read(links[chart.get(_R)]))
            # txPr holds formatting, not label or title content. An empty placeholder
            # run round-trips as the string "None" in openpyxl.
            for node in tree.findall(".//{*}txPr//{*}t"):
                if node.text == "None":
                    node.text = None
            _series(tree, sheet, at, fields)
            size = anchor.find("{*}ext")
            fields[sheet, "chart", at] = (
                _chart_fields(tree),
                dict(size.attrib) if size is not None else None,
            )


def _chart_fields(node: Any) -> tuple[Any, ...]:
    """Use expanded names and ordered children. Ignore XML prefixes and indentation."""
    children = tuple(_chart_fields(child) for child in node if isinstance(child.tag, str))
    return node.tag, dict(node.attrib), None if children else node.text, children


def _series(tree: Any, sheet: str, at: str, fields: Fields) -> None:
    for i, series in enumerate(tree.findall(".//{*}ser"), 1):
        key = f"{at} #{i}"
        caches = []
        for node in series.findall(".//{*}numCache") + series.findall(".//{*}strCache"):
            caches.append(_chart_fields(node))
            node.getparent().remove(node)
        if caches:
            fields[sheet, "chart cache", key] = caches
        # set_categories writes numRef even for labels. _text_categories corrects
        # the cache type on save. Compare the category binding, including its formula.
        for category in series.findall("{*}cat/{*}numRef"):
            category.tag = category.tag.removesuffix("numRef") + "strRef"
        fields[sheet, "series", key] = _chart_fields(series)
        series.getparent().remove(series)


def _package_fields(path: Path, fields: Fields) -> None:
    from lxml import etree

    with zipfile.ZipFile(path) as archive:
        names = ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")
        for name, part in sheet_parts({n: archive.read(n) for n in names}).items():
            _charts(archive, part, name, fields)
            sheet = etree.fromstring(archive.read(part))
            for formula in sheet.iterfind(".//{*}c/{*}f"):
                cell = formula.getparent()
                value = cell.findtext("{*}v")
                if value or cell.get("t") == "str":
                    fields[name, "recalculated", cell.get("r")] = (cell.get("t", "n"), value)


def snapshot(path: Path, workbook: Any) -> Fields:
    # Style zero applies even to cells with no explicit style reference.
    fields: Fields = {
        ("", "style", "default"): (
            _xml(workbook._fonts[0]),
            _xml(workbook._fills[0]),
            _xml(workbook._borders[0]),
            _xml(workbook._alignments[0]),
            _xml(workbook._protections[0]),
        )
    }
    for sheet in workbook.worksheets:
        fields[sheet.title, "sheet", ""] = True
        _cells(sheet, fields)
        _layout(path, sheet, fields)
    for name, definition in workbook.defined_names.items():
        fields["", "name", name] = _xml(definition)
    _package_fields(path, fields)
    return fields
