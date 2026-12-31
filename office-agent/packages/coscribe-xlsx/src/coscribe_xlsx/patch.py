"""New values, formulas and looks for cells, written into the workbook's own parts (0091).

openpyxl rebuilds the whole file, so it rounds numbers and drops what it does not know. For a
change of cells only the sheet, the formula results it reaches, the chart caches that show them
and the style table have to change. A new sheet is a part of its own that the workbook names.
Every other part keeps its bytes. What this cannot do with certainty is `Unsupported`, and the
caller rebuilds the workbook as before."""

from __future__ import annotations

import re
import tempfile
import zipfile
from bisect import bisect_left
from collections.abc import Callable, Collection
from html import unescape
from itertools import count
from pathlib import Path
from typing import Any

from .affected import Area, Cell, Reached, References, Unsupported, formulas, reached
from .affected import address as _address
from .blocks import Block
from .calc import CellError, as_cached, evaluate, put_result, report_errors
from .cell_styles import PART as STYLES
from .cell_styles import CellStyles, style_of
from .chart_caches import refresh, shows
from .package_parts import part_xml
from .parts import NAMESPACE, REL_ID, rels_path, resolve_part, sheet_parts
from .precedents import Fields
from .references import vml_formulas
from .shared_xml import shared_sheet_xml

_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
# An error of the calculator's own says nothing about the value Excel would show.
_EXCEL_ERRORS = {"#DIV/0!", "#N/A", "#NULL!", "#NUM!", "#REF!", "#VALUE!"}
_CHAIN = "xl/calcChain.xml"
# A total skips the cells that hold another total. The other two read the formula itself.
TOTALS = re.compile(r"\b(?:SUBTOTAL|AGGREGATE)\s*\(", re.IGNORECASE)
_READS_FORMULAS = re.compile(r"\b(?:ISFORMULA|FORMULATEXT)\s*\(", re.IGNORECASE)
_COUNTS_SHEETS = re.compile(r"\bSHEETS?\s*\(", re.IGNORECASE)
BOOK, BOOK_LINKS, _TYPES = "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "[Content_Types].xml"
_LINKED = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_LISTED = "{http://schemas.openxmlformats.org/package/2006/content-types}Override"
_WORKSHEET = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
_WORKSHEET_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
_CONTROL_FORMULAS = ("fmlaLink", "fmlaRange", "fmlaTxbx", "fmlaGroup")


def _targets(workbook: Any, blocks: list[Block]) -> set[Cell]:
    """Every cell the call names."""
    cells: set[Cell] = set()
    for block in blocks:
        for i, row in enumerate(block.cells, block.row):
            last = i == block.row + len(block.cells) - 1
            end = max(i, block.fill_down_to or i) if last else i
            for j, cell in enumerate(row, block.col):
                if cell.note:
                    raise Unsupported("a note")
                cells.update((block.sheet, r, j) for r in range(i, end + 1))
    return cells


def add_sheet(entries: dict[str, bytes], name: str) -> str:
    """Put an empty sheet after the others and return its part. Excel allows a sheet without
    sizes and margins of its own, and then uses its defaults."""
    from lxml import etree

    book, links, types = (etree.fromstring(entries[p]) for p in (BOOK, BOOK_LINKS, _TYPES))
    sheets = book.find(NAMESPACE + "sheets")
    if sheets is None:
        raise Unsupported("a workbook without a list of sheets")
    taken = {part.casefold() for part in entries}
    part = next(p for n in count(1) if (p := f"xl/worksheets/sheet{n}.xml") not in taken)
    ids = {link.get("Id") for link in links}
    link = next(i for n in count(1) if (i := f"rId{n}") not in ids)
    number = max((int(sheet.get("sheetId")) for sheet in sheets), default=0) + 1
    etree.SubElement(
        sheets, NAMESPACE + "sheet", {"name": name, "sheetId": str(number), REL_ID: link}
    )
    etree.SubElement(links, _LINKED, Id=link, Type=_WORKSHEET, Target=f"/{part}")
    etree.SubElement(types, _LISTED, PartName=f"/{part}", ContentType=_WORKSHEET_TYPE)
    for where, root in ((BOOK, book), (BOOK_LINKS, links), (_TYPES, types)):
        entries[where] = part_xml(root)
    sheet = etree.Element(NAMESPACE + "worksheet", nsmap={None: NAMESPACE[1:-1]})
    etree.SubElement(sheet, NAMESPACE + "sheetData")
    entries[part] = part_xml(sheet)
    return part


def refuse_waiting_formulas(
    entries: dict[str, bytes],
    added: list[str],
    formulas: dict[Cell, str],
    written: Collection[Cell] = (),
) -> None:
    """What a new sheet changes without a changed cell that a formula reads: the number of
    sheets, and every address on the sheet that was an error until now."""
    if not added:
        return
    texts = [text for cell, text in formulas.items() if cell not in written]
    texts += names_of(entries).values()
    if any(map(_COUNTS_SHEETS.search, [*texts, *formulas.values()])):
        raise Unsupported("a formula that counts the sheets")
    texts += drawn_texts(entries)
    for sheet in added:
        name = re.escape(sheet.replace("'", "''"))
        named = re.compile(rf"[':]{name}'!|(?<![\w.\]']){name}!", re.IGNORECASE)
        if any(map(named.search, texts)):
            raise Unsupported("a formula that already names the new sheet")


def names_of(entries: dict[str, bytes]) -> dict[tuple[str, str], str]:
    """The text of each defined name, by the number of its sheet, if any, and itself."""
    from lxml import etree

    return {
        (node.get("localSheetId", ""), node.get("name", "")): node.text or ""
        for node in etree.fromstring(entries[BOOK]).iter(NAMESPACE + "definedName")
    }


def drawn_texts(entries: dict[str, bytes]) -> list[str]:
    """The charts, shapes and controls as text, for a search of the formulas in them."""
    return [
        unescape(data.decode("utf-8", "replace"))
        for part, data in entries.items()
        if part.startswith(("xl/charts/", "xl/drawings/", "xl/ctrlProps/"))
        and part.endswith((".xml", ".vml"))
    ]


def _refuse_bound_cells(
    workbook: Any, values: dict[Cell, Any], filled: dict[Cell, Area | None]
) -> None:
    """A cell that something else in the file repeats or fills."""
    from openpyxl.utils import range_boundaries

    held: list[tuple[str, tuple[Any, ...]]] = []
    for sheet in workbook.worksheets:
        for table in sheet.tables.values():
            left, top, right, bottom = range_boundaries(table.ref)
            if table.headerRowCount != 0:
                held.append((sheet.title, (left, top, right, top)))
            if table.totalsRowCount:
                held.append((sheet.title, (left, bottom, right, bottom)))
        for merged in sheet.merged_cells.ranges:
            held.extend(
                (sheet.title, (column, row, column, row))
                for row, column in merged.cells
                if (row, column) != (merged.min_row, merged.min_col)
            )
    held.extend((cell[0], area) for cell, area in filled.items() if area)
    changed = Reached(values)
    if any(changed.touch(sheet, area) for sheet, area in held):
        raise Unsupported("a table heading, a merged cell or a filled range")


class CellPatch:
    """One edit, checked against the original before anything is written.

    Made before the cells are written to the openpyxl workbook, and bound to it after."""

    def __init__(
        self,
        path: Path,
        workbook: Any,
        blocks: list[Block],
        before: Fields,
        *,
        preserve_shared: Collection[str] = (),
        ordinary_members: dict[str, set[str]] | None = None,
    ) -> None:
        self.path = path
        self.before = before
        self.workbook = workbook
        self.was = {
            cell: (known.data_type, known.value, style_of(known)) if known else None
            for cell in _targets(workbook, blocks)
            for known in [
                workbook[cell[0]]._cells.get(cell[1:]) if cell[0] in workbook.sheetnames else None
            ]
        }
        self.old_formulas = {cell: area for cell, _, area in formulas(workbook)}
        with zipfile.ZipFile(path) as archive:
            self.infos = archive.infolist()
            self.entries = {info.filename: archive.read(info) for info in self.infos}
        self.added = [
            name
            for name in dict.fromkeys(block.sheet for block in blocks)
            if name not in workbook.sheetnames
        ]
        for name in self.added:
            self.infos.append(zipfile.ZipInfo(add_sheet(self.entries, name)))
        self.parts = sheet_parts(self.entries)
        self._ordinary_members = ordinary_members or {}
        self._shared_sources = {name: self.entries[self.parts[name]] for name in preserve_shared}

    def bind(self) -> None:
        """Take over what the written workbook now has in those cells."""
        self.values, self.looks = self._changes()
        _refuse_bound_cells(self.workbook, self.values, self.old_formulas)
        self.references = References(self.workbook)
        self.texts = {cell: text for cell, text, _ in formulas(self.workbook)}
        self.expanded: dict[Cell, str] = {}
        refuse_waiting_formulas(self.entries, self.added, self.texts, self.values)
        stale = {
            cell
            for cell in self.texts
            if cell in self.values or (cell[0], "recalculated", _address(cell)) not in self.before
        }
        self.affected = reached(self.workbook, self.values, stale, self.references)
        self.changed = Reached({*self.values, *self.affected})
        self._refuse_repeated_text()

    def _changes(self) -> tuple[dict[Cell, tuple[str, Any]], dict[Cell, Any]]:
        """The type and value, and the look, of each cell where they really change."""
        from openpyxl.utils.datetime import to_excel

        values: dict[Cell, tuple[str, Any]] = {}
        looks = {}
        for where, was in self.was.items():
            cell = self.workbook[where[0]]._cells[where[1:]]
            kind, value, style = was or ("n", None, style_of(None))
            if style_of(cell) != style:
                looks[where] = style, cell
            # Writing nothing clears a cell, also one that holds an empty text.
            if (kind, value) == (cell.data_type, cell.value) and cell.value != "":
                continue
            kind, value = cell.data_type, cell.value
            if kind == "f":
                value = str(value).removeprefix("=")
            elif kind == "d":
                serial: Callable[[Any, Any], float] = to_excel
                kind, value = "n", serial(value, self.workbook.epoch)
            elif value is None or value == "":
                kind, value = "n", None
            values[where] = kind, value
        return values, looks

    def _refuse_repeated_text(self) -> None:
        """Text of a shape or the state of a control that shows a changed cell."""
        from lxml import etree

        if any(name.startswith("_xmlsignatures/") for name in self.entries):
            raise Unsupported("a digital signature")
        if self.affected:
            root = etree.fromstring(self.entries[BOOK])
            rules = root.find(NAMESPACE + "calcPr")
            if rules is not None and (rules.get("iterate") in ("1", "true")):
                raise Unsupported("iterative calculation")
        owners = {
            resolve_part(part, rel.get("Target")): sheet
            for sheet, part in self.parts.items()
            if (rels := rels_path(part)) in self.entries
            for rel in etree.fromstring(self.entries[rels])
            if rel.get("TargetMode") != "External"
        }
        for name, data in self.entries.items():
            shown: set[str] = set()
            if name.endswith(".vml"):
                shown.update(vml_formulas(data))
            elif name.startswith(("xl/drawings/", "xl/ctrlProps/")) and name.endswith(".xml"):
                for node in etree.fromstring(data).iter():
                    shown.update(node.get(key, "") for key in ("textlink", *_CONTROL_FORMULAS))
            elif name == "docProps/custom.xml":
                shown.update(n.get("linkTarget", "") for n in etree.fromstring(data))
            for formula in shown - {""}:
                if shows(formula, self.references, self.changed, owners.get(name, "")):
                    raise Unsupported("a shape or a control that shows a changed cell")

    def save(self, target: Path) -> dict[str, Any]:
        """Write the patched workbook to `target` and report its formulas as `recalculate` does."""
        from lxml import etree

        touched = {cell[0] for cell in (*self.changed.cells, *self.looks)}
        roots = {name: etree.fromstring(self.entries[self.parts[name]]) for name in touched}
        sheets = {name: SheetCells(root) for name, root in roots.items()}
        self._release_shared_formulas(sheets)
        for cell, (kind, value) in self.values.items():
            _put_value(sheets[cell[0]].node(cell), kind, value)
        self._put_looks(sheets)
        self._forget_formulas()
        for name, root in roots.items():
            self._keep(name, root)
        results = self._calculate(target) if self.affected else {}
        for cell in self.affected:
            put_result(sheets[cell[0]].node(cell), results[cell[0]][_address(cell)])
        for name, root in roots.items():
            if original := self._shared_sources.get(name):
                self.entries[self.parts[name]] = shared_sheet_xml(
                    root, original, self._ordinary_members.get(name)
                )
            else:
                self._keep(name, root)
        self._charts({name: sheet.nodes for name, sheet in sheets.items()})
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for info in self.infos:
                archive.writestr(info, self.entries[info.filename])
        report = report_errors(results, len(self.texts), self.before)
        if kept := sorted(self.references.foreign - self.affected):
            report["unchanged"] = [f"{cell[0]}!{_address(cell)}" for cell in kept]
        return report

    def _keep(self, sheet: str, root: Any) -> None:
        self.entries[self.parts[sheet]] = part_xml(root)

    def _release_shared_formulas(self, sheets: dict[str, SheetCells]) -> None:
        """Cells that repeat the formula of a cell get their own text before it goes."""
        for name, sheet in sheets.items():
            shared: dict[str, list[tuple[str, Any]]] = {}
            for address, node in sheet.nodes.items():
                formula = node.find(NAMESPACE + "f")
                if formula is not None and formula.get("t") == "shared":
                    shared.setdefault(formula.get("si", ""), []).append((address, formula))
            for group in shared.values():
                first = next((at for at, formula in group if formula.text), "")
                if (name, *_position(first or "A1")) not in self.values:
                    continue
                for address, formula in group:
                    if (cell := (name, *_position(address))) not in self.values:
                        formula.attrib.clear()
                        formula.text = self.texts[cell]

    def _put_looks(self, sheets: dict[str, SheetCells]) -> None:
        if not self.looks:
            return
        if STYLES not in self.entries:
            raise Unsupported("a workbook without a style table")
        styles = CellStyles(self.entries[STYLES])
        for where, (old, cell) in self.looks.items():
            node = sheets[where[0]].node(where)
            node.set("s", str(styles.look(int(node.get("s", "0")), old, cell)))
        self.entries[STYLES] = styles.data()

    def _forget_formulas(self) -> None:
        """Excel repairs a workbook whose list of formulas names a cell without one."""
        from lxml import etree

        gone = {cell for cell in self.values if cell in self.old_formulas} - self.texts.keys()
        if not gone or _CHAIN not in self.entries:
            return
        order = etree.fromstring(self.entries[BOOK]).iter(NAMESPACE + "sheet")
        numbers = {node.get("sheetId"): node.get("name") for node in order}
        root = etree.fromstring(self.entries[_CHAIN])
        sheet = "0"
        for node in list(root):
            # An entry without a sheet number is on the sheet of the one before it.
            sheet = node.get("i", sheet)
            node.set("i", sheet)
            if (numbers.get(sheet, ""), *_position(node.get("r"))) in gone:
                root.remove(node)
        if not len(root):
            raise Unsupported("the last formula of the workbook")
        self.entries[_CHAIN] = part_xml(root)

    def _refuse_read_formulas(self) -> None:
        """The other cells are only values while the affected ones are worked out."""
        names = [self.workbook.defined_names, *(s.defined_names for s in self.workbook.worksheets)]
        for name in (defined for scope in names for defined in scope.values()):
            text = name.attr_text or ""
            if TOTALS.search(text) or _READS_FORMULAS.search(text):
                raise Unsupported("a name that stands for a total or reads a formula")
        affected = [self.texts[cell] for cell in self.affected]
        if any(map(_READS_FORMULAS.search, affected)):
            raise Unsupported("a formula that reads another formula")
        if any(map(TOTALS.search, affected)) and any(
            TOTALS.search(text) for cell, text in self.texts.items() if cell not in self.affected
        ):
            raise Unsupported("a total that can hold another total")

    def _calculate(self, target: Path) -> dict[str, dict[str, Any]]:
        """The affected formulas, worked out from the values the other cells keep.

        A formula the calculator does not know then only matters where the edit reaches it.
        """
        from lxml import etree

        self._refuse_read_formulas()
        changed = {}
        for sheet in {cell[0] for cell in self.texts}:
            root = etree.fromstring(self.entries[self.parts[sheet]])
            for address, node in _nodes(root).items():
                formula = node.find(NAMESPACE + "f")
                if formula is None:
                    continue
                cell = (sheet, *_position(address))
                if cell in self.affected:
                    # A missing result with an implicit type makes IronCalc print a
                    # diagnostic to stdout. Spell out the schema default in this
                    # private calculation copy, without inventing a cached value.
                    if node.get("t") is None and node.find(NAMESPACE + "v") is None:
                        node.set("t", "n")
                    # A shared formula stands in full only in its first cell.
                    formula.attrib.clear()
                    # A split shared formula needs its original text on disk. Only
                    # the calculation copy needs the full sum range of a SUMIF.
                    text = self.texts[cell]
                    calculation = self.references.calculation_text(text, cell)
                    if calculation is not None and calculation != text:
                        self.expanded[cell] = text
                        formula.text = calculation
                    else:
                        formula.text = text
                else:
                    node.remove(formula)
            changed[self.parts[sheet]] = etree.tostring(root, encoding="UTF-8")
        with tempfile.TemporaryDirectory(prefix="coscribe_calc_") as folder:
            copy = Path(folder) / f"calc{target.suffix}"
            with zipfile.ZipFile(copy, "w") as archive:
                for info in self.infos:
                    name = info.filename
                    archive.writestr(name, changed.get(name) or self.entries[name])
            results, unchecked, problem = evaluate(copy, original=self.path)
        if problem or unchecked:
            raise Unsupported("a formula the calculator cannot check")
        for cell in self.affected:
            value = results.get(cell[0], {}).get(address := _address(cell))
            known = self.before.get((cell[0], "recalculated", address))
            if value is None or (
                isinstance(value, CellError)
                and value not in _EXCEL_ERRORS
                and known != ("e", str(value))
            ):
                raise Unsupported("a formula the calculator cannot check")
        return results

    def _charts(self, sheets: dict[str, dict[str, Any]]) -> None:
        from lxml import etree

        for name, data in self.entries.items():
            if not (name.startswith("xl/charts/") and name.endswith(".xml")):
                continue
            root = etree.fromstring(data)
            if refresh(
                root, self.references, self.changed, lambda cell: sheets[cell[0]][_address(cell)]
            ):
                self.entries[name] = part_xml(root)


class SheetCells:
    """A worksheet's cells by address, with room for a cell the file does not have yet."""

    def __init__(self, root: Any) -> None:
        self.nodes = _nodes(root)
        self._root = root
        self._data = root.find(NAMESPACE + "sheetData")
        self._rows = {int(row.get("r", "0")): row for row in self._data}
        self._order = sorted(self._rows)
        if 0 in self._rows or "" in self.nodes:
            raise Unsupported("rows or cells without an address")

    def node(self, cell: Cell) -> Any:
        from lxml import etree

        address = _address(cell)
        if address not in self.nodes:
            row = self.row(cell[1])
            node = etree.Element(NAMESPACE + "c", r=address)
            before = [c for c in row if _position(c.get("r"))[1] < cell[2]]
            row.insert(len(before), node)
            # Only a hint for reading, and wrong once the row is wider.
            row.attrib.pop("spans", None)
            self.nodes[address] = node
            self._stretch(cell)
        return self.nodes[address]

    def row(self, number: int) -> Any:
        from lxml import etree

        if number not in self._rows:
            row = etree.Element(NAMESPACE + "row", r=str(number))
            at = bisect_left(self._order, number)
            if at:
                self._rows[self._order[at - 1]].addnext(row)
            else:
                self._data.insert(0, row)
            self._order.insert(at, number)
            self._rows[number] = row
        return self._rows[number]

    def _stretch(self, cell: Cell) -> None:
        from openpyxl.utils import get_column_letter, range_boundaries

        used = self._root.find(NAMESPACE + "dimension")
        if used is None:
            return
        left, top, right, bottom = (int(edge or 0) for edge in range_boundaries(used.get("ref")))
        first = f"{get_column_letter(min(left, cell[2]))}{min(top, cell[1])}"
        last = f"{get_column_letter(max(right, cell[2]))}{max(bottom, cell[1])}"
        used.set("ref", first if first == last else f"{first}:{last}")


def _nodes(root: Any) -> dict[str, Any]:
    return {node.get("r", ""): node for node in root.iter(NAMESPACE + "c")}


def _position(address: str) -> tuple[int, int]:
    from openpyxl.utils.cell import coordinate_to_tuple

    return coordinate_to_tuple(address)


def _put_value(node: Any, kind: str, value: Any) -> None:
    from lxml import etree

    if node.get("cm") or node.get("vm"):
        raise Unsupported("a cell with a rich value")
    for child in list(node):
        if child.tag != NAMESPACE + "extLst":
            node.remove(child)
    node.attrib.pop("t", None)
    node.attrib.pop("ph", None)
    if value is None:
        return
    if kind == "f":
        holder = etree.Element(NAMESPACE + "f")
        holder.text = value
    elif kind == "s":
        # In the cell itself, so that the shared table keeps its bytes.
        node.set("t", "inlineStr")
        holder = etree.Element(NAMESPACE + "is")
        text = etree.SubElement(holder, NAMESPACE + "t")
        text.set(_XML_SPACE, "preserve")
        text.text = value
    else:
        holder = etree.Element(NAMESPACE + "v")
        if kind == "e":
            holder.text = value
            node.set("t", "e")
        else:
            holder.text, shape = as_cached(value)
            if shape:
                node.set("t", shape)
    node.insert(0, holder)
