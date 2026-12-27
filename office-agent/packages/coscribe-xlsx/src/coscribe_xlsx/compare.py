"""Excel fields that survive a save, keyed by the object a person can locate (0084)."""

from __future__ import annotations

import zipfile
from collections.abc import Iterator, Mapping
from copy import copy
from io import BytesIO
from pathlib import Path
from typing import Any

from .columns import explicit_width_starts, sheet_spans
from .opening import open_workbook
from .parts import NAMESPACE, REL_ID, Members, located_cells, rels_path, resolve_part, sheet_parts
from .remainder import remainder

# (sheet, field, address). Never grant a whole worksheet part to a cell operation.
Key = tuple[str, str, str]
Fields = dict[Key, Any]
_Gaps = dict[Key, str]


def describe(key: Key) -> str:
    sheet, kind, address = key
    where = f"{sheet}!{address}" if sheet and address else sheet or address
    return f"{kind} {where}"


def _xml(obj: Any) -> bytes:
    from openpyxl.xml.functions import tostring

    return bytes(tostring(obj.to_tree()))


def _look(cell: Any) -> tuple[Any, ...]:
    """What a style says. Its number changes whenever another style is added before it."""
    return (
        cell.number_format,
        _xml(cell.font),
        _xml(cell.fill),
        _xml(cell.border),
        _xml(cell.alignment),
        _xml(cell.protection),
        cell.quotePrefix,
    )


def _cells(sheet: Any, fields: Fields) -> None:
    styles: dict[int, Any] = {}
    name = sheet.title
    # A cell that names no style has the first one, so that one says nothing about a cell.
    plain = _span_look(sheet, sheet.parent._cell_styles[0])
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
        style = cell.style_id
        if style not in styles:
            styles[style] = _look(cell)
        if cell.has_style and styles[style] != plain:
            fields[name, "style", address] = styles[style]
        if cell.comment:
            fields[name, "note", address] = (cell.comment.text, cell.comment.author)
        if cell.hyperlink:
            fields[name, "link", address] = (cell.hyperlink.target, cell.hyperlink.location)


def table_binding(table: Any) -> tuple[Any, ...]:
    from openpyxl.xml.functions import tostring

    return (
        table.ref,
        table.headerRowCount,
        table.totalsRowCount,
        tuple(table.column_names),
        tostring(table.autoFilter.to_tree()) if table.autoFilter else None,
    )


def _layout(path: Path | BytesIO, sheet: Any, fields: Fields) -> None:
    from openpyxl.styles.styleable import StyleableObject
    from openpyxl.utils import get_column_letter

    name = sheet.title
    spans = sheet_spans(sheet, explicit_width_starts(path, name)) if sheet.column_dimensions else []
    looks: dict[tuple[int, ...], Any] = {}

    def look(cell: Any) -> tuple[Any, ...]:
        # A style can be written on all 16,384 columns or on thousands of rows.
        style = tuple(cell._style)
        if style not in looks:
            looks[style] = _look(cell)
        return looks[style]  # type: ignore[no-any-return]

    for span in spans:
        styled = look(StyleableObject(sheet, span.style)) if span.style is not None else None
        for index in range(span.min, span.max + 1):
            col = get_column_letter(index)
            if span.width is not None:
                fields[name, "width", col] = span.width
            if any(span.look.values()) or span.style:
                fields[name, "column", col] = (span.look, styled)
    for row, dimension in sheet.row_dimensions.items():
        setting: dict[str, Any] = dict(dimension)
        if "s" in setting:
            setting["s"] = look(dimension)
        fields[name, "row", str(row)] = setting
    for area in sheet.merged_cells.ranges:
        fields[name, "merge", str(area)] = True
    # A save may omit the default column outline. Keep the workbook itself untouched.
    layout = sheet.sheet_format
    if layout.outlineLevelCol == 0:
        layout = copy(layout)
        layout.outlineLevelCol = None
    fields[name, "layout", ""] = _xml(layout)
    # Omitted rightToLeft and explicit false both mean left-to-right. A sheet
    # can have a different direction in each workbook window.
    rtl_views = sorted(view.workbookViewId for view in sheet.views.sheetView if view.rightToLeft)
    if rtl_views:
        fields[name, "direction", ""] = rtl_views
    fields[name, "freeze", ""] = sheet.freeze_panes
    fields[name, "tab_color", ""] = str(sheet.sheet_properties.tabColor)
    fields[name, "print", ""] = (
        _xml(sheet.page_setup),
        _xml(sheet.page_margins),
        sheet.print_title_rows,
        sheet.print_title_cols,
        # The sheet is already in the key. Its name changes on rename, the ranges do not.
        tuple(sorted(area.coord for area in sheet._print_area.ranges)),
    )
    fields[name, "visibility", ""] = sheet.sheet_state
    if sheet.auto_filter.ref:
        fields[name, "filter", ""] = _xml(sheet.auto_filter)
    for table in sheet.tables.values():
        fields[name, "table", table.displayName] = table_binding(table)
    for area in sheet.conditional_formatting:
        for i, rule in enumerate(sheet.conditional_formatting[area], 1):
            fields[name, "rule", f"{area.sqref} #{i}"] = (
                _xml(rule),
                _xml(rule.dxf) if rule.dxf else None,
            )
    for rule in sheet.data_validations.dataValidation:
        fields[name, "validation", str(rule.sqref)] = _xml(rule)


def _span_look(sheet: Any, style: Any) -> tuple[Any, ...] | None:
    from openpyxl.styles.styleable import StyleableObject

    return None if style is None else _look(StyleableObject(sheet, style))


def _links(entries: Mapping[str, bytes], part: str, kind: str | None = None) -> dict[str, str]:
    from lxml import etree

    rels = rels_path(part)
    if rels not in entries:
        return {}
    return {
        rel.get("Id"): resolve_part(part, rel.get("Target"))
        for rel in etree.fromstring(entries[rels])
        if rel.get("TargetMode") != "External"
        and (kind is None or rel.get("Type", "").endswith("/" + kind))
    }


def _geometry(anchor: Any) -> tuple[Any, ...]:
    """Normalize drawing units without rounding sub-cell movements to pixels."""
    from lxml import etree

    def marker(end: str) -> tuple[int, ...]:
        point = anchor.find(f"{{*}}{end}")
        return tuple(
            int(point.findtext("{*}" + k, "0")) for k in ("col", "colOff", "row", "rowOff")
        )

    kind = etree.QName(anchor).localname
    if kind == "twoCellAnchor":
        return kind, marker("from"), marker("to"), anchor.get("editAs", "twoCell")
    size = anchor.find("{*}ext")
    extent = int(size.get("cx")), int(size.get("cy"))
    if kind == "absoluteAnchor":
        pos = anchor.find("{*}pos")
        return kind, (int(pos.get("x")), int(pos.get("y"))), extent
    return kind, marker("from"), extent


def chart_places(
    entries: Mapping[str, bytes], part: str
) -> Iterator[tuple[str, tuple[Any, ...], str]]:
    """The first cell, the exact place and the part of each chart on a sheet.

    Follow worksheet → drawing → chart. File numbers can change when sheets move."""
    from lxml import etree
    from openpyxl.utils import get_column_letter

    for drawing in _links(entries, part, "drawing").values():
        links = _links(entries, drawing, "chart")
        for anchor in etree.fromstring(entries[drawing]):
            chart = anchor.find(".//{*}chart")
            if chart is None:
                continue
            col = int(anchor.findtext("{*}from/{*}col", "0")) + 1
            row = int(anchor.findtext("{*}from/{*}row", "0")) + 1
            at = f"{get_column_letter(col)}{row}"
            yield at, _geometry(anchor), links[chart.get(REL_ID)]


def _charts(
    entries: Mapping[str, bytes], part: str, sheet: str, fields: Fields, gaps: _Gaps | None
) -> None:
    from lxml import etree

    positions: dict[str, dict[tuple[Any, ...], str]] = {}
    for at, geometry, chart in chart_places(entries, part):
        group = positions.setdefault(at, {})
        if geometry in group:
            if gaps is not None:
                gaps[sheet, "chart", at] = "ambiguous_chart"
                continue
            raise ValueError(f"Several charts at {sheet}!{at}. Choose one chart first.")
        group[geometry] = chart

    for at, group in positions.items():
        # Keep single-chart receipts stable. Within a shared label, rank by position,
        # never by XML order, file number or relationship ID.
        for index, geometry in enumerate(sorted(group), 1):
            address = at if len(group) == 1 else f"{at}@{index}"
            tree = etree.fromstring(entries[group[geometry]])
            # txPr holds formatting, not label or title content. An empty placeholder
            # run round-trips as the string "None" in openpyxl.
            for node in tree.findall(".//{*}txPr//{*}t"):
                if node.text == "None":
                    node.text = None
            _series(tree, sheet, address, fields)
            fields[sheet, "chart", address] = (_xml_fields(tree), geometry)


def _xml_fields(node: Any) -> tuple[Any, ...]:
    """Use expanded names and ordered children. Ignore XML prefixes and indentation."""
    children = tuple(_xml_fields(child) for child in node if isinstance(child.tag, str))
    return node.tag, dict(node.attrib), None if children else node.text, children


def _series(tree: Any, sheet: str, at: str, fields: Fields) -> None:
    for i, series in enumerate(tree.findall(".//{*}ser"), 1):
        key = f"{at} #{i}"
        caches = []
        formats = []
        for node in series.findall(".//{*}numCache") + series.findall(".//{*}strCache"):
            for code in node.findall("{*}formatCode"):
                # An axis or a label can show its numbers in the format kept here.
                if code.text and code.text != "General":
                    formats.append((node.getparent().findtext("{*}f"), code.text))
                node.remove(code)
            caches.append(_xml_fields(node))
            node.getparent().remove(node)
        if caches:
            fields[sheet, "chart cache", key] = caches
        if formats:
            fields[sheet, "chart number format", key] = formats
        # set_categories writes numRef even for labels. _text_categories corrects
        # the cache type on save. Compare the category binding, including its formula.
        for category in series.findall("{*}cat/{*}numRef"):
            category.tag = category.tag.removesuffix("numRef") + "strRef"
        fields[sheet, "series", key] = _xml_fields(series)
        series.getparent().remove(series)


def _hidden_members(report: Any) -> frozenset[tuple[str, str, Any]]:
    # x refers to the cache field's shared items. Captions and item order can
    # change independently, and an Excel string "1" differs from the number 1.
    hidden = set()
    for i, field in enumerate(report.pivotFields):
        for item in field.items:
            if not item.h:
                continue
            if i >= len(report.cache.cacheFields):
                raise ValueError(f"Unverified pivot filter field on {report.name}")
            source = report.cache.cacheFields[i]
            members = source.sharedItems
            if members is None or item.x is None or not 0 <= item.x < len(members._fields):
                raise ValueError(f"Unverified pivot filter on {report.name} ({source.name})")
            member = members._fields[item.x]
            hidden.add((source.name, member.tagname, getattr(member, "v", None)))
    return frozenset(hidden | _chosen_pages(report))


def _member(cache: Any, field: int, index: int | None) -> tuple[str, Any] | None:
    """A cache field's shared item. Its position moves when the cache is written again."""
    items = cache.cacheFields[field].sharedItems if field < len(cache.cacheFields) else None
    if items is None or index is None or not 0 <= index < len(items._fields):
        return None
    return items._fields[index].tagname, getattr(items._fields[index], "v", None)


def _chosen_pages(report: Any) -> set[tuple[str, str, Any]]:
    chosen = set()
    for page in report.pageFields:
        if page.item is None:
            continue
        items = report.pivotFields[page.fld].items if page.fld < len(report.pivotFields) else ()
        member = _member(report.cache, page.fld, items[page.item].x) if items else None
        if member is None:
            raise ValueError(f"Unverified pivot page filter on {report.name}")
        chosen.add((report.cache.cacheFields[page.fld].name, "page", member))
    return chosen


def _pivot_data(workbook: Any, cache: Any) -> tuple[str, str, tuple[Any, ...]]:
    """Where the source rows came from, and the copy of them kept inside the workbook."""
    source = cache.cacheSource.worksheetSource if cache.cacheSource else None
    sheet, area = (source.sheet or "", source.ref or "") if source else ("", "")
    if source and source.name and not area:
        for owner in workbook.worksheets:
            if source.name in owner.tables:
                sheet, area = owner.title, owner.tables[source.name].ref
    rows = []
    for row in cache.records.r if cache.records else ():
        values = []
        for column, value in enumerate(row._fields):
            known = value.tagname, getattr(value, "v", None)
            if value.tagname == "x":
                known = _member(cache, column, value.v) or known
            values.append(known)
        rows.append(tuple(values))
    return sheet, area, tuple(rows)


def full_calc_on_load(root: Any) -> bool | None:
    props = root.find("{*}calcPr")
    if props is None or "fullCalcOnLoad" not in props.attrib:
        return None
    return props.get("fullCalcOnLoad") in ("1", "true")


def _pivots(
    entries: Mapping[str, bytes],
    workbook: Any,
    parts: dict[str, str],
    fields: Fields,
    gaps: _Gaps | None,
) -> None:
    from lxml import etree

    # openpyxl loads cache objects separately for each sheet. Object identity
    # would split shared caches and equality would merge identical clones.
    root = etree.fromstring(entries["xl/workbook.xml"])
    links = _links(entries, "xl/workbook.xml", "pivotCacheDefinition")
    bindings = {
        int(node.get("cacheId")): links[node.get(REL_ID)]
        for node in root.findall("{*}pivotCaches/{*}pivotCache")
    }
    on_load = full_calc_on_load(root)
    groups: dict[str, set[tuple[str, str]]] = {}
    for sheet in workbook.worksheets:
        if not sheet._pivots:
            continue
        reports = _links(entries, parts[sheet.title], "pivotTable")
        definitions = {
            etree.fromstring(entries[part]).get("name"): part for part in reports.values()
        }
        for report in sheet._pivots:
            name = report.name
            part = bindings[report.cacheId]
            # A report also links to the cache directly. A conflicting link
            # leaves the shared state ambiguous even if cacheId looks right.
            direct = _links(entries, definitions[name], "pivotCacheDefinition")
            if set(direct.values()) != {part}:
                if gaps is None:
                    raise ValueError(f"Unverified pivot cache at {sheet.title}!{name}")
                gaps[sheet.title, "pivot cache", name] = "ambiguous_pivot_cache"
            groups.setdefault(part, set()).add((sheet.title, name))
            try:
                fields[sheet.title, "pivot filter", name] = _hidden_members(report)
            except ValueError:
                if gaps is None:
                    raise
                gaps[sheet.title, "pivot filter", name] = "ambiguous_pivot_filter"
            fields[sheet.title, "pivot data", name] = _pivot_data(workbook, report.cache)
            fields[sheet.title, "refreshOnLoad", name] = bool(report.cache.refreshOnLoad)
            fields[sheet.title, "fullCalcOnLoad", name] = on_load

    for reports_sharing_cache in groups.values():
        members = frozenset(reports_sharing_cache)
        for title, name in members:
            fields[title, "pivot cache", name] = members


_X14 = "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}"
_XM = "{http://schemas.microsoft.com/office/excel/2006/main}"


def _rule_links(sheet: Any, name: str) -> dict[str, list[tuple[Key, str, str, str]]]:
    from openpyxl.worksheet.cell_range import MultiCellRange

    # openpyxl groups repeated ranges and drops the extension IDs. Recover the
    # same ordinal from the worksheet, counting ordinary rules as well.
    positions: dict[str, int] = {}
    links: dict[str, list[tuple[Key, str, str, str]]] = {}
    for group in sheet.findall(f"{NAMESPACE}conditionalFormatting"):
        area = str(MultiCellRange(group.get("sqref", "")))
        for base in group.findall(f"{NAMESPACE}cfRule"):
            positions[area] = positions.get(area, 0) + 1
            key = (name, "rule", f"{area} #{positions[area]}")
            ids = base.findall(f"{NAMESPACE}extLst/{NAMESPACE}ext/{_X14}id")
            for link in ids:
                uri = link.getparent().get("uri", "")
                identifier = link.text if len(ids) == 1 else None
                links.setdefault(identifier or "", []).append((key, area, base.get("type"), uri))
    return links


def _extended_rules(sheet: Any, name: str, fields: Fields, gaps: _Gaps | None) -> None:
    """Join worksheet extensions to the original rule, never by extension order."""
    from openpyxl.worksheet.cell_range import MultiCellRange

    def uncertain(key: Key) -> None:
        if gaps is None:
            raise ValueError(f"Cannot verify the x14 extension for {describe(key)}")
        gaps[key] = "ambiguous_x14_rule"

    modern: dict[str, list[Any]] = {}
    for rule in sheet.iter(f"{_X14}cfRule"):
        modern.setdefault(rule.get("id", ""), []).append(rule)

    if not modern and sheet.find(f".//{_X14}id") is None:
        return

    for identifier, owners in _rule_links(sheet, name).items():
        matches = modern.pop(identifier, [])
        if not identifier or len(owners) != 1 or len(matches) != 1:
            for owner, *_ in owners:
                uncertain(owner)
            continue
        owner, area, kind, uri = owners[0]
        extension = matches[0]
        parent = extension.getparent()
        ranges = parent.findall(f"{_XM}sqref")
        try:
            target = str(MultiCellRange(ranges[0].text or "")) if len(ranges) == 1 else ""
        except (TypeError, ValueError):
            target = ""
        if (
            owner not in fields
            or parent.tag != f"{_X14}conditionalFormatting"
            or not target
            or target != area
            or extension.get("type") != kind
        ):
            uncertain(owner)
            continue
        container = parent.getparent()
        if container.tag != f"{_X14}conditionalFormattings" or container.getparent() is None:
            uncertain(owner)
            continue
        fields[owner] = (
            fields[owner],
            uri,
            container.getparent().get("uri"),
            dict(parent.attrib),
            _xml_fields(extension),
        )

    # Standalone extensions have no reliable ordinal in the legacy rule list.
    standalone: dict[str, int] = {}
    for rules in modern.values():
        for rule in rules:
            parent = rule.getparent()
            area = parent.findtext(f"{_XM}sqref") or "unknown range"
            index = standalone[area] = standalone.get(area, 0) + 1
            uncertain((name, "rule", f"{area} #x14-{index}"))


def _exact_moments(sheet: Any, name: str, fields: Fields) -> None:
    """openpyxl reads a date to the millisecond, and one Excel cannot show as an error."""
    read = {
        address
        for (owner, kind, address), value in fields.items()
        if owner == name and kind == "cell" and value[0] in ("d", "e")
    }
    if not read:
        return
    for address, node in located_cells(sheet):
        if address in read and node.get("t", "n") == "n":
            # Programs differ in the last digits of one moment. This keeps a tenth of a
            # millisecond apart.
            serial = round(float(node.findtext(NAMESPACE + "v", "0")), 9)
            fields[name, "cell", address] += (serial,)


def _result(cell: Any) -> tuple[str, str | None]:
    return cell.get("t", "n"), cell.findtext(NAMESPACE + "v")


def _filled_by_arrays(sheet: Any) -> list[tuple[int, ...]]:
    """The ranges whose cells hold the results of one array formula in the first of them."""
    from openpyxl.utils.cell import range_boundaries

    found = []
    for formula in sheet.iter(NAMESPACE + "f"):
        area = formula.get("ref", "")
        if formula.get("t") == "array" and ":" in area:
            found.append(tuple(int(edge or 0) for edge in range_boundaries(area)))
    return found


def _inside(address: str, areas: list[tuple[int, ...]]) -> bool:
    from openpyxl.utils.cell import coordinate_to_tuple

    if not areas:
        return False
    row, column = coordinate_to_tuple(address)
    return any(a[0] <= column <= a[2] and a[1] <= row <= a[3] for a in areas)


def _package_fields(
    path: Path | BytesIO, workbook: Any, fields: Fields, gaps: _Gaps | None
) -> None:
    from lxml import etree

    with zipfile.ZipFile(path) as archive:
        entries = Members(archive)
        names = ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")
        parts = sheet_parts({n: entries[n] for n in names})
        if any(sheet._pivots for sheet in workbook.worksheets):
            _pivots(entries, workbook, parts, fields, gaps)
        for name, part in parts.items():
            _charts(entries, part, name, fields, gaps)
            sheet = etree.fromstring(entries[part])
            _exact_moments(sheet, name, fields)
            _extended_rules(sheet, name, fields, gaps)
            # openpyxl has no round-trip representation for these worksheet settings.
            for tag, label in (
                ("cellWatches", "watched cells"),
                ("ignoredErrors", "ignored errors"),
            ):
                node = sheet.find(NAMESPACE + tag)
                if node is not None:
                    fields[name, label, ""] = _xml_fields(node)
            filled = _filled_by_arrays(sheet)
            for address, cell in located_cells(sheet):
                if cell.find(NAMESPACE + "f") is None:
                    key = (name, "cell", address)
                    if _inside(address, filled) and (known := fields.pop(key, None)):
                        text = cell.get("t") in ("s", "inlineStr")
                        result = ("str", str(known[1])) if text else _result(cell)
                        fields[name, "recalculated", address] = result
                    continue
                value = cell.findtext(NAMESPACE + "v")
                # An empty value is a result only where it can be an empty text.
                if value or (value is not None and cell.get("t") == "str"):
                    fields[name, "recalculated", address] = _result(cell)
        fields.update(remainder(archive, parts))


def snapshot(path: Path | bytes, workbook: Any = None) -> Fields:
    """Read fields from an XLSX path or its bytes, optionally reusing a loaded workbook."""
    return _snapshot(path, workbook, None)


def _snapshot(path: Path | bytes, workbook: Any, gaps: _Gaps | None) -> Fields:
    source = BytesIO(path) if isinstance(path, bytes) else path
    if workbook is None:
        workbook = open_workbook(source)
    from openpyxl.styles.styleable import StyleableObject

    # Style zero applies even to cells with no explicit style reference.
    fields: Fields = {
        ("", "style", "default"): (
            _xml(workbook._fonts[0]),
            _xml(workbook._fills[0]),
            _xml(workbook._borders[0]),
            _xml(workbook._alignments[0]),
            _xml(workbook._protections[0]),
            _look(StyleableObject(workbook.worksheets[0], workbook._cell_styles[0]))
            if workbook.worksheets
            else None,
        )
    }
    for style in workbook._named_styles:
        fields["", "named style", style.name] = (
            style.builtinId,
            bool(style.hidden),
            style.number_format,
            *map(_xml, (style.font, style.fill, style.border, style.alignment, style.protection)),
        )
    for sheet in workbook.worksheets:
        fields[sheet.title, "sheet", ""] = True
        _cells(sheet, fields)
        _layout(source, sheet, fields)
        # A local name shadows a workbook name even when the formula text is unchanged.
        for name, definition in sheet.defined_names.items():
            # The key identifies the owner. Removing an earlier sheet only renumbers it.
            local = copy(definition)
            local.localSheetId = None
            fields[sheet.title, "name", name] = _xml(local)
    for name, definition in workbook.defined_names.items():
        fields["", "name", name] = _xml(definition)
    _package_fields(source, workbook, fields, gaps)
    return fields


def compare_fields(original: bytes, candidate: bytes) -> tuple[Fields, Fields, _Gaps]:
    """Retain independent findings on a read-only check. Writers use strict snapshot()."""
    gaps: _Gaps = {}
    before = _snapshot(original, None, gaps)
    after = _snapshot(candidate, None, gaps)
    # An ambiguous chart also owns its series and caches. Omit those fields on
    # both sides so a missing observation cannot look like an addition or loss.
    if gaps:
        for fields in (before, after):
            for key in list(fields):
                sheet, kind, address = key
                if kind in ("chart", "chart cache", "chart number format", "series"):
                    # A shared cell can have ranked placements on the unambiguous side.
                    owner = (sheet, "chart", address.split()[0].partition("@")[0])
                else:
                    owner = key
                if owner in gaps:
                    del fields[key]
    return before, after, gaps
