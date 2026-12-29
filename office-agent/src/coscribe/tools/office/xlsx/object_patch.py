"""New sheets, charts and settings, written into the workbook's own parts (0098).

openpyxl has carried out the operations already, so what they mean is decided there. Here only the
elements they name go into the file, and every other element and part stays. What cannot be placed
with certainty is `Unsupported`, and the caller rebuilds the workbook as before."""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

from coscribe_xlsx.affected import Unsupported, formulas
from coscribe_xlsx.calc import report_errors
from coscribe_xlsx.cell_styles import PART as STYLES
from coscribe_xlsx.cell_styles import CellStyles, spreadsheet_element
from coscribe_xlsx.package_parts import declare, free_part, links_of, part_xml, relate
from coscribe_xlsx.parts import NAMESPACE, REL_ID, rels_path, resolve_part, sheet_parts
from coscribe_xlsx.patch import (
    BOOK,
    TOTALS,
    SheetCells,
    add_sheet,
    drawn_texts,
    names_of,
    refuse_waiting_formulas,
)
from coscribe_xlsx.precedents import Fields

from .chart_values import fill_points
from .engine_objects import cache_series, conditional_rule, validation_rule

_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYPES = "[Content_Types].xml"
_CHART_TYPE = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
_DRAWING_TYPE = "application/vnd.openxmlformats-officedocument.drawing+xml"
_WORKSHEET = tuple(
    "sheetPr dimension sheetViews sheetFormatPr cols sheetData sheetCalcPr sheetProtection "
    "protectedRanges scenarios autoFilter sortState dataConsolidate customSheetViews mergeCells "
    "phoneticPr conditionalFormatting dataValidations hyperlinks printOptions pageMargins "
    "pageSetup headerFooter rowBreaks colBreaks customProperties cellWatches ignoredErrors "
    "smartTags drawing legacyDrawing legacyDrawingHF drawingHF picture oleObjects controls "
    "AlternateContent webPublishItems tableParts extLst".split()
)
_SHEET_PR = ("tabColor", "outlinePr", "pageSetUpPr")
_VIEW = ("pane", "selection", "pivotSelection", "extLst")
_STYLES = tuple(
    "numFmts fonts fills borders cellStyleXfs cellXfs cellStyles dxfs tableStyles colors "
    "extLst".split()
)
_WORKBOOK = tuple(
    "fileVersion fileSharing workbookPr AlternateContent revisionPtr workbookProtection bookViews "
    "sheets functionGroups externalReferences definedNames calcPr oleSize customWorkbookViews "
    "pivotCaches smartTagPr smartTagTypes webPublishing fileRecoveryPr webPublishObjects "
    "extLst".split()
)
# What these return depends on the sheets, names and layout of the workbook, which no address in
# the formula shows.
_ASKS_THE_WORKBOOK = re.compile(r"\b(?:INDIRECT|EVALUATE|CELL|INFO|GET\.\w+)\s*\(", re.IGNORECASE)
_ONLY_LOOKS = {"tab_color", "freeze", "chart", "delete_chart", "conditional", "validation", "print"}


class ObjectPatch:
    """`ops`, which `workbook` has and the file does not yet."""

    def __init__(
        self, path: Path, workbook: Any, charts: dict[str, list[Any]], before: Fields
    ) -> None:
        """`charts` holds the charts of each sheet as openpyxl read them from the file."""
        self.workbook = workbook
        self.before = before
        self._had = charts
        self.texts = {cell: text for cell, text, _ in formulas(workbook)}
        with zipfile.ZipFile(path) as archive:
            self.infos = {info.filename: info for info in archive.infolist()}
            self.entries = {name: archive.read(name) for name in self.infos}
        self.new_charts: list[str] = []
        self._roots: dict[str, Any] = {}

    def apply(self, ops: list[dict[str, Any]]) -> None:
        if any(name.startswith("_xmlsignatures/") for name in self.entries):
            raise Unsupported("a digital signature")
        texts = [*self.texts.values(), *names_of(self.entries).values()]
        if any(op["op"] not in _ONLY_LOOKS for op in ops) and any(
            map(_ASKS_THE_WORKBOOK.search, texts)
        ):
            raise Unsupported("a formula that asks for something of the workbook")
        self._sheets()
        for op in ops:
            if op["op"] in ("chart", "delete_chart", "add_sheet"):
                continue
            put = getattr(self, "_" + op["op"], None)
            if put is None:
                raise Unsupported(f"the operation {op['op']}")
            put(op)
        for name in dict.fromkeys(op["sheet"] for op in ops if op["op"].endswith("chart")):
            self._charts(name)
        for part, root in self._roots.items():
            self.entries[part] = part_xml(root)

    def write(self, target: Path) -> dict[str, Any]:
        """Save to `target` and report the formulas, whose results no operation here changes."""
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in self.entries.items():
                archive.writestr(self.infos.get(name) or name, data)
        return report_errors({}, len(self.texts), self.before)

    def fill_new_charts(self, target: Path, saved: Any, values: Any) -> None:
        """The points of a new chart that are results of formulas."""
        from lxml import etree

        filled = False
        for part in self.new_charts:
            root = etree.fromstring(self.entries[part])
            if fill_points(root, saved, values):
                self.entries[part] = part_xml(root)
                filled = True
        if filled:
            self.write(target)

    def _root(self, part: str) -> Any:
        from lxml import etree

        if part not in self._roots:
            if part not in self.entries:
                raise Unsupported(f"a workbook without {part}")
            self._roots[part] = etree.fromstring(self.entries[part])
        return self._roots[part]

    def _worksheet(self, name: str) -> Any:
        root = self._root(self.parts[name])
        if root.tag != NAMESPACE + "worksheet":
            raise Unsupported("a sheet that is not a worksheet")
        return root

    def _sheets(self) -> None:
        """Add the new sheets, and put the list in the order the workbook has now."""
        old = list(sheet_parts(self.entries))
        added = [name for name in self.workbook.sheetnames if name not in old]
        if set(self.workbook.sheetnames) != {*old, *added}:
            raise Unsupported("another list of sheets")
        refuse_waiting_formulas(self.entries, added, self.texts)
        for name in added:
            add_sheet(self.entries, name)
        self.parts = sheet_parts(self.entries)
        for name in added:
            if (colour := self.workbook[name].sheet_properties.tabColor) is not None:
                self._set_tab_colour(name, colour)
        if self.workbook.sheetnames == [*old, *added]:
            return
        book = self._root(BOOK)
        sheets = book.find(NAMESPACE + "sheets")
        nodes = {node.get("name"): node for node in sheets}
        for name in self.workbook.sheetnames:
            sheets.append(nodes[name])
        # These name a sheet by its place in the list.
        places = {str(i): str(self.workbook.sheetnames.index(name)) for i, name in enumerate(old)}
        for node in book.iter(NAMESPACE + "definedName"):
            if (place := node.get("localSheetId")) is not None:
                node.set("localSheetId", places.get(place, place))
        for view in book.iter(NAMESPACE + "workbookView"):
            view.set("activeTab", places.get(view.get("activeTab", "0"), "0"))

    def _tab_color(self, op: dict[str, Any]) -> None:
        self._set_tab_colour(op["sheet"], self.workbook[op["sheet"]].sheet_properties.tabColor)

    def _set_tab_colour(self, sheet: str, colour: Any) -> None:
        settings = _child(self._worksheet(sheet), "sheetPr", _WORKSHEET)
        _replace(settings, [spreadsheet_element("tabColor", colour)], _SHEET_PR)

    def _cols(self, op: dict[str, Any]) -> None:
        from openpyxl.utils import column_index_from_string

        first, _, last = str(op["cols"]).partition(":")
        start, end = column_index_from_string(first), column_index_from_string(last or first)
        group = _child(self._worksheet(op["sheet"]), "cols", _WORKSHEET)
        free = start
        found = []
        for node in sorted(group, key=lambda node: int(node.get("min"))):
            low, high = int(node.get("min")), int(node.get("max"))
            for left, right in ((low, min(high, start - 1)), (max(low, end + 1), high)):
                if left <= right:
                    found.append(_columns(node, left, right))
            left, right = max(low, start), min(high, end)
            if left > right:
                continue
            if free < left:
                found.append(_columns(None, free, left - 1, op))
            found.append(_columns(node, left, right, op))
            free = right + 1
        if free <= end:
            found.append(_columns(None, free, end, op))
        for node in list(group):
            group.remove(node)
        group.extend(sorted(found, key=lambda node: int(node.get("min"))))

    def _rows(self, op: dict[str, Any]) -> None:
        names = names_of(self.entries).values()
        if "hidden" in op and any(map(TOTALS.search, [*self.texts.values(), *names])):
            raise Unsupported("a total that can leave out hidden rows")
        cells = SheetCells(self._worksheet(op["sheet"]))
        first, _, last = str(op["rows"]).partition(":")
        for number in range(int(first), int(last or first) + 1):
            row = cells.row(number)
            if "height" in op:
                row.set("ht", f"{float(op['height']):.15g}")
                row.set("customHeight", "1")
            if "hidden" in op:
                _flag(row, "hidden", op["hidden"])

    def _freeze(self, op: dict[str, Any]) -> None:
        views = _child(self._worksheet(op["sheet"]), "sheetViews", _WORKSHEET)
        if not len(views):
            views.append(views.makeelement(NAMESPACE + "sheetView", {"workbookViewId": "0"}))
        view = self.workbook[op["sheet"]].sheet_view
        for node in views[0].findall(NAMESPACE + "pane"):
            views[0].remove(node)
        new = [spreadsheet_element("selection", item) for item in view.selection]
        if view.pane is not None:
            new.insert(0, spreadsheet_element("pane", view.pane))
        _replace(views[0], new, _VIEW)

    def _merge(self, op: dict[str, Any]) -> None:
        from openpyxl.worksheet.cell_range import CellRange

        root, wanted = self._worksheet(op["sheet"]), CellRange(op["range"])
        group = _child(root, "mergeCells", _WORKSHEET)
        same = [node for node in group if CellRange(node.get("ref")).coord == wanted.coord]
        for node in same:
            group.remove(node)
        if not op.get("undo"):
            self._merge_cells(op["sheet"], root, wanted)
            group.append(group.makeelement(NAMESPACE + "mergeCell", {"ref": wanted.coord}))
        if len(group):
            group.set("count", str(len(group)))
        else:
            root.remove(group)

    def _merge_cells(self, sheet: str, root: Any, area: Any) -> None:
        """Only the first cell of merged cells is shown, with its border around all of them."""
        from openpyxl.utils import get_column_letter
        from openpyxl.worksheet.cell_range import CellRange

        cells = SheetCells(root)
        first = area.min_row, area.min_col
        for address, node in cells.nodes.items():
            if len(node) and not CellRange(address).isdisjoint(area):
                if address != f"{get_column_letter(first[1])}{first[0]}":
                    raise Unsupported("merged cells that lose what is in them")
        styles = self._cell_styles()
        blank = type(self.workbook[sheet].cell(*first)._style)()
        for row, column in {*area.top, *area.bottom, *area.left, *area.right} - {first}:
            cell = self.workbook[sheet]._cells.get((row, column))
            if cell is not None and cell._style.borderId:
                node = cells.node((sheet, row, column))
                node.set("s", str(styles.look(int(node.get("s", "0")), blank, cell)))

    def _cell_styles(self) -> CellStyles:
        styles = CellStyles(part_xml(self._root(STYLES)))
        self._roots[STYLES] = styles.root
        return styles

    def _conditional(self, op: dict[str, Any]) -> None:
        from openpyxl.formatting.formatting import ConditionalFormatting

        root, rule = self._worksheet(op["sheet"]), conditional_rule(op)
        known = [int(node.get("priority", 0)) for node in root.iter("{*}cfRule")]
        group = ConditionalFormatting(op["range"], cfRule=[rule])
        element = spreadsheet_element("conditionalFormatting", group)
        element[0].set("priority", str(1 + max(known, default=0)))
        if rule.dxf is not None:
            looks = _child(self._root(STYLES), "dxfs", _STYLES)
            looks.append(spreadsheet_element("dxf", rule.dxf))
            looks.set("count", str(len(looks)))
            element[0].set("dxfId", str(len(looks) - 1))
        _insert(root, element, _WORKSHEET)

    def _validation(self, op: dict[str, Any]) -> None:
        group = _child(self._worksheet(op["sheet"]), "dataValidations", _WORKSHEET)
        group.append(spreadsheet_element("dataValidation", validation_rule(op)))
        group.set("count", str(len(group)))

    def _print(self, op: dict[str, Any]) -> None:
        root, sheet = self._worksheet(op["sheet"]), self.workbook[op["sheet"]]
        if "landscape" in op or op.get("fit_width"):
            page = _child(root, "pageSetup", _WORKSHEET)
            if "landscape" in op:
                page.set("orientation", sheet.page_setup.orientation)
            if op.get("fit_width"):
                page.set("fitToWidth", str(sheet.page_setup.fitToWidth))
                page.set("fitToHeight", "0")
                settings = _child(root, "sheetPr", _WORKSHEET)
                _child(settings, "pageSetUpPr", _SHEET_PR).set("fitToPage", "1")
        place = str(self.workbook.sheetnames.index(op["sheet"]))
        if op.get("repeat_rows"):
            self._define("_xlnm.Print_Titles", sheet.print_titles, place)
        if op.get("area"):
            self._define("_xlnm.Print_Area", sheet.print_area, place)

    def _name(self, op: dict[str, Any]) -> None:
        self._define(str(op["name"]), str(op["ref"]).lstrip("="))

    def _define(self, name: str, text: str, place: str | None = None) -> None:
        # The file's own names, and those that an operation before this one gave.
        given = [node.text or "" for node in self._root(BOOK).iter(NAMESPACE + "definedName")]
        texts = [*self.texts.values(), *given, *drawn_texts(self.entries)]
        # A formula may use the print names too, with or without the prefix.
        plain = re.escape(name.removeprefix("_xlnm."))
        used = re.compile(rf"(?<![\w.])(?:_xlnm\.)?{plain}(?![\w.])", re.IGNORECASE)
        if any(used.search(text) or _ASKS_THE_WORKBOOK.search(text) for text in texts):
            raise Unsupported("a name that a formula uses")
        names = _child(self._root(BOOK), "definedNames", _WORKBOOK)
        for node in list(names):
            if node.get("localSheetId") == place and (
                node.get("name", "").casefold() == name.casefold()
            ):
                names.remove(node)
        node = names.makeelement(NAMESPACE + "definedName", {"name": name})
        if place is not None:
            node.set("localSheetId", place)
        node.text = text
        names.append(node)

    def _charts(self, sheet: str) -> None:
        present = getattr(self.workbook[sheet], "_charts", [])
        had = self._had.get(sheet, [])
        gone = [chart for chart in had if not any(chart is c for c in present)]
        new = [chart for chart in present if not any(chart is c for c in had)]
        if gone:
            self._remove_charts(sheet, len(gone), {_corner(chart) for chart in gone})
        for chart in new:
            self._add_chart(sheet, chart)

    def _drawing(self, sheet: str) -> str | None:
        part = self.parts[sheet]
        node = self._worksheet(sheet).find(NAMESPACE + "drawing")
        if node is None:
            return None
        targets = {rel.get("Id"): rel.get("Target") for rel in links_of(self.entries, part)}
        return str(resolve_part(part, targets[node.get(REL_ID)]))

    def _remove_charts(self, sheet: str, count: int, corners: set[tuple[int, int]]) -> None:
        drawing = self._drawing(sheet)
        if drawing is None:
            raise Unsupported("a chart that is not in the sheet's drawing")
        links = links_of(self.entries, drawing)
        found = []
        for anchor in self._root(drawing):
            charts = anchor.findall(
                ".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"
            )
            at = tuple(int(anchor.findtext(f"{{*}}from/{{*}}{k}", "0")) for k in ("col", "row"))
            if charts and at in corners:
                if len(charts) > 1 or anchor.find("{*}grpSp") is not None:
                    raise Unsupported("a chart in a group")
                found.append((anchor, charts[0].get(REL_ID)))
        if len(found) != count:
            raise Unsupported("a chart that openpyxl does not see")
        for anchor, link in found:
            anchor.getparent().remove(anchor)
            for rel in list(links):
                if rel.get("Id") == link:
                    links.remove(rel)
                    self.entries[rels_path(drawing)] = part_xml(links)
                    self._drop(resolve_part(drawing, rel.get("Target")))

    def _drop(self, part: str) -> None:
        """Take out a part and what only it links to."""
        from lxml import etree

        if part not in self.entries or part in self._linked():
            return
        own = list(_targets(self.entries, rels_path(part)))
        for name in (part, rels_path(part)):
            self.entries.pop(name, None)
        types = etree.fromstring(self.entries[_TYPES])
        for node in list(types):
            if node.get("PartName") == f"/{part}":
                types.remove(node)
        self.entries[_TYPES] = part_xml(types)
        for target in own:
            self._drop(target)

    def _linked(self) -> set[str]:
        return {
            target
            for name in self.entries
            if name.endswith(".rels")
            for target in _targets(self.entries, name)
        }

    def _add_chart(self, sheet: str, chart: Any) -> None:
        from lxml import etree
        from openpyxl.drawing.spreadsheet_drawing import SpreadsheetDrawing
        from openpyxl.xml.functions import tostring

        cache_series(self.workbook, chart)
        part = free_part("xl/charts/chart1.xml", b"", self.entries)
        self.entries[part] = part_xml(etree.fromstring(tostring(chart._write())))
        declare(self.entries, part, ("Override", _CHART_TYPE))
        self.new_charts.append(part)

        holder: Any = SpreadsheetDrawing()
        holder.charts = [chart]
        page = etree.fromstring(tostring(holder._write()))
        drawing = self._drawing(sheet)
        if drawing is None:
            drawing = free_part("xl/drawings/drawing1.xml", b"", self.entries)
            self._roots[drawing] = page.makeelement(page.tag, nsmap=page.nsmap)
            self.entries[drawing] = b""
            declare(self.entries, drawing, ("Override", _DRAWING_TYPE))
            links = links_of(self.entries, self.parts[sheet])
            link = relate(links, f"{_OFFICE}/drawing", f"/{drawing}")
            self.entries[rels_path(self.parts[sheet])] = part_xml(links)
            _child(self._worksheet(sheet), "drawing", _WORKSHEET).set(REL_ID, link)
        root = self._root(drawing)
        links = links_of(self.entries, drawing)
        link = relate(links, f"{_OFFICE}/chart", f"/{part}")
        self.entries[rels_path(drawing)] = part_xml(links)
        used = [int(node.get("id", 0)) for node in root.iter("{*}cNvPr")]
        anchor = page[0]
        shape = next(anchor.iter("{*}cNvPr"))
        shape.set("id", str(max(used, default=0) + 1))
        shape.set("name", f"Chart {shape.get('id')}")
        next(node for node in anchor.iter() if node.get(REL_ID)).set(REL_ID, link)
        root.append(anchor)


def refuse_locked_structure(entries: dict[str, bytes], names: str) -> None:
    """Excel asks for the password before it changes the list of sheets of such a workbook."""
    from lxml import etree

    lock = etree.fromstring(entries[BOOK]).find(NAMESPACE + "workbookProtection")
    if lock is not None and lock.get("lockStructure") in ("1", "true"):
        raise ValueError(
            f"The structure of this workbook is locked (Protect Workbook in Excel), so {names}. "
            "Nothing was changed. The user can unlock it in Excel (Review > Protect Workbook); "
            "cells of the sheets it has can still be written"
        )


def _targets(entries: dict[str, bytes], rels: str) -> Iterator[str]:
    from lxml import etree

    if rels not in entries:
        return
    folder, _, name = rels.rpartition("_rels/")
    for rel in etree.fromstring(entries[rels]):
        if rel.get("TargetMode") != "External":
            yield resolve_part(folder + name.removesuffix(".rels"), rel.get("Target"))


def _corner(chart: Any) -> tuple[int, int]:
    start = getattr(chart.anchor, "_from", None)
    return (start.col, start.row) if start is not None else (0, 0)


def _name_of(node: Any) -> str:
    from lxml import etree

    return str(etree.QName(node).localname) if isinstance(node.tag, str) else ""


def _insert(root: Any, node: Any, order: tuple[str, ...]) -> None:
    """After every child that the schema has before it or with it."""
    place = order.index(_name_of(node))
    later = order[place + 1 :]
    at = next((i for i, child in enumerate(root) if _name_of(child) in later), len(root))
    root.insert(at, node)


def _child(root: Any, name: str, order: tuple[str, ...]) -> Any:
    node = root.find(NAMESPACE + name)
    if node is None:
        node = root.makeelement(NAMESPACE + name)
        _insert(root, node, order)
    return node


def _replace(root: Any, new: list[Any], order: tuple[str, ...]) -> None:
    for tag in {node.tag for node in new}:
        for old in root.findall(tag):
            root.remove(old)
    for node in new:
        _insert(root, node, order)


def _flag(node: Any, name: str, on: Any) -> None:
    if on:
        node.set(name, "1")
    else:
        node.attrib.pop(name, None)


def _columns(node: Any, first: int, last: int, op: dict[str, Any] | None = None) -> Any:
    from lxml import etree

    new = etree.Element(NAMESPACE + "col") if node is None else deepcopy(node)
    new.set("min", str(first))
    new.set("max", str(last))
    if op and "width" in op:
        new.set("width", f"{float(op['width']):.15g}")
        new.set("customWidth", "1")
    if op and "hidden" in op:
        _flag(new, "hidden", op["hidden"])
    return new
