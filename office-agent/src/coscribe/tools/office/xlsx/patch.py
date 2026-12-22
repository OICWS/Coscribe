"""New values for existing cells, written into the workbook's own parts (batch 43 B1).

openpyxl rebuilds the whole file, so it rounds numbers and drops what it does not know. For a
change of plain values only the sheet, the formula results it reaches and the chart caches that
show them have to change. Every other part keeps its bytes. What this cannot do with certainty
is `Unsupported`, and the caller rebuilds the workbook as before."""

from __future__ import annotations

import re
import tempfile
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from coscribe_xlsx.parts import NAMESPACE, sheet_parts

from .affected import Area, Cell, Reached, References, Unsupported, formulas, reached
from .blocks import Block
from .calc import CellError, as_cached, evaluate, put_result, report_errors
from .precedents import Fields

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
# An error of the calculator's own says nothing about the value Excel would show.
_EXCEL_ERRORS = {"#DIV/0!", "#N/A", "#NULL!", "#NUM!", "#REF!", "#VALUE!"}
_VML_FORMULA = re.compile(r"<\w+:Fmla(?!Macro)\w+>([^<]*)<")
_CONTROL_FORMULAS = ("fmlaLink", "fmlaRange", "fmlaTxbx", "fmlaGroup")


def _address(cell: Cell) -> str:
    from openpyxl.utils import get_column_letter

    return f"{get_column_letter(cell[2])}{cell[1]}"


def _new_values(workbook: Any, blocks: list[Block]) -> dict[Cell, tuple[str, Any]]:
    """The type and value of each cell that really changes."""
    from openpyxl.cell import Cell as ExcelCell
    from openpyxl.styles.numbers import is_date_format
    from openpyxl.utils.datetime import to_excel

    values: dict[Cell, tuple[str, Any]] = {}
    for block in blocks:
        if block.sheet not in workbook.sheetnames:
            raise Unsupported("a new sheet")
        if block.like or block.like_row or block.fill_down_to:
            raise Unsupported("a copied look")
        sheet = workbook[block.sheet]
        for i, row in enumerate(block.cells, block.row):
            for j, cell in enumerate(row, block.col):
                if cell.style or cell.note:
                    raise Unsupported("a style or a note")
                new = ExcelCell(sheet, row=i, column=j, value=cell.value)
                if cell.text:
                    new.data_type = "s"
                old = sheet._cells.get((i, j))
                where = (block.sheet, i, j)
                values.pop(where, None)
                same = old is not None and (old.data_type, old.value) == (new.data_type, new.value)
                # Writing nothing clears a cell, also one that holds an empty text.
                if same and new.value != "":
                    continue
                if old is None or "f" in (old.data_type, new.data_type):
                    raise Unsupported("a formula or a cell the file does not have")
                kind, value = new.data_type, new.value
                if kind == "d":
                    if not is_date_format(old.number_format):
                        raise Unsupported("a date in a cell without a date format")
                    serial: Callable[[Any, Any], float] = to_excel
                    kind, value = "n", serial(value, workbook.epoch)
                if value is None or value == "":
                    kind, value = "n", None
                values[where] = kind, value
    return values


def _refuse_bound_cells(workbook: Any, values: dict[Cell, Any]) -> None:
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
    held.extend((cell[0], area) for cell, _, area in formulas(workbook) if area)
    changed = Reached(values)
    if any(changed.touch(sheet, area) for sheet, area in held):
        raise Unsupported("a table heading, a merged cell or a filled range")


class CellPatch:
    """One edit, checked against the original before anything is written."""

    def __init__(self, path: Path, workbook: Any, blocks: list[Block], before: Fields) -> None:
        self.values = _new_values(workbook, blocks)
        _refuse_bound_cells(workbook, self.values)
        self.before = before
        self.references = References(workbook)
        self.texts = {cell: text for cell, text, _ in formulas(workbook)}
        stale = {
            cell for cell in self.texts if (cell[0], "recalculated", _address(cell)) not in before
        }
        self.affected = reached(workbook, self.values, stale, self.references)
        self.changed = Reached({*self.values, *self.affected})
        with zipfile.ZipFile(path) as archive:
            self.infos = archive.infolist()
            self.entries = {info.filename: archive.read(info) for info in self.infos}
        self.parts = sheet_parts(self.entries)
        self._refuse_repeated_text()

    def _refuse_repeated_text(self) -> None:
        """Text of a shape or the state of a control that shows a changed cell."""
        from lxml import etree

        if any(name.startswith("_xmlsignatures/") for name in self.entries):
            raise Unsupported("a digital signature")
        if self.affected:
            root = etree.fromstring(self.entries["xl/workbook.xml"])
            rules = root.find(NAMESPACE + "calcPr")
            if rules is not None and (
                rules.get("iterate") in ("1", "true")
                or rules.get("fullPrecision") in ("0", "false")
            ):
                raise Unsupported("iterative or rounded calculation")
        shown: set[str] = set()
        for name, data in self.entries.items():
            if name.endswith(".vml"):
                shown.update(_VML_FORMULA.findall(data.decode("utf-8", "replace")))
            elif name.startswith(("xl/drawings/", "xl/ctrlProps/")) and name.endswith(".xml"):
                for node in etree.fromstring(data).iter():
                    shown.update(node.get(key, "") for key in ("textlink", *_CONTROL_FORMULAS))
            elif name == "docProps/custom.xml":
                shown.update(n.get("linkTarget", "") for n in etree.fromstring(data))
        for formula in shown - {""}:
            if self._shows(formula):
                raise Unsupported("a shape or a control that shows a changed cell")

    def _shows(self, formula: str) -> bool:
        reads = self.references.read(formula.lstrip("="))
        return reads.unknown or any(self.changed.touch(*area) for area in reads.areas)

    def save(self, target: Path) -> dict[str, Any]:
        """Write the patched workbook to `target` and report its formulas as `recalculate` does."""
        from lxml import etree

        touched = {cell[0] for cell in self.changed.cells}
        roots = {name: etree.fromstring(self.entries[self.parts[name]]) for name in touched}
        for name, cells in self._by_sheet(roots, self.values):
            for node, cell in cells:
                _put_value(node, *self.values[cell])
            self._keep(name, roots[name])
        results = self._calculate(target) if self.affected else {}
        for name, cells in self._by_sheet(roots, self.affected):
            for node, cell in cells:
                put_result(node, results[name][_address(cell)])
            self._keep(name, roots[name])
        self._charts({name: _nodes(root) for name, root in roots.items()})
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for info in self.infos:
                archive.writestr(info, self.entries[info.filename])
        report = report_errors(results, len(self.texts), self.before)
        if kept := sorted(self.references.foreign - self.affected):
            report["unchanged"] = [f"{cell[0]}!{_address(cell)}" for cell in kept]
        return report

    def _keep(self, sheet: str, root: Any) -> None:
        from lxml import etree

        self.entries[self.parts[sheet]] = etree.tostring(
            root, xml_declaration=True, encoding="UTF-8", standalone=True
        )

    @staticmethod
    def _by_sheet(roots: dict[str, Any], cells: Any) -> Iterator[tuple[str, list[Any]]]:
        for name, root in roots.items():
            wanted = [cell for cell in cells if cell[0] == name]
            if not wanted:
                continue
            nodes = _nodes(root)
            if any(_address(cell) not in nodes for cell in wanted):
                raise Unsupported("a cell the file does not have")
            yield name, [(nodes[_address(cell)], cell) for cell in wanted]

    def _calculate(self, target: Path) -> dict[str, dict[str, Any]]:
        """The affected formulas, worked out from the values the other cells keep.

        A formula the calculator does not know then only matters where the edit reaches it.
        """
        from lxml import etree

        changed = {}
        for sheet in {cell[0] for cell in self.texts}:
            root = etree.fromstring(self.entries[self.parts[sheet]])
            for address, node in _nodes(root).items():
                formula = node.find(NAMESPACE + "f")
                if formula is None:
                    continue
                cell = (sheet, *_position(address))
                if cell in self.affected:
                    # A shared formula stands in full only in its first cell.
                    formula.attrib.clear()
                    formula.text = self.texts[cell]
                else:
                    node.remove(formula)
            changed[self.parts[sheet]] = etree.tostring(root, encoding="UTF-8")
        with tempfile.TemporaryDirectory(prefix="coscribe_calc_") as folder:
            copy = Path(folder) / f"calc{target.suffix}"
            with zipfile.ZipFile(copy, "w") as archive:
                for info in self.infos:
                    name = info.filename
                    archive.writestr(name, changed.get(name) or self.entries[name])
            results, unchecked, problem = evaluate(copy)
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
            stale = [
                node
                for node in root.iter("{*}f", "{*}sqref")
                if node.text and self._shows(node.text)
            ]
            for node in stale:
                self._fill(node, sheets)
            if stale:
                self.entries[name] = etree.tostring(
                    root, xml_declaration=True, encoding="UTF-8", standalone=True
                )

    def _fill(self, formula: Any, sheets: dict[str, dict[str, Any]]) -> None:
        """Bring the points of one chart range that changed up to date."""
        from lxml import etree

        holder = formula.getparent()
        reads = self.references.read(formula.text)
        kind = {_C + "numRef": "numCache", _C + "strRef": "strCache"}.get(holder.tag, "")
        cache = holder.find(_C + kind) if kind else None
        if cache is None or reads.unknown or len(reads.areas) != 1:
            raise Unsupported("a chart whose saved points cannot be matched to cells")
        ((sheet, area),) = reads.areas
        cells = list(_line(sheet, area))
        count = cache.find(_C + "ptCount")
        if count is None or count.get("val") != str(len(cells)):
            raise Unsupported("a chart whose saved points cannot be matched to cells")
        points = {point.get("idx"): point for point in cache.findall(_C + "pt")}
        for index, cell in enumerate(cells):
            if cell not in self.changed.cells:
                continue
            node = sheets[sheet][_address(cell)]
            text = _point(node, number=kind == "numCache")
            if text is None and holder.getparent().tag == _C + "cat" and len(node):
                raise Unsupported("a chart label that is not the kind the chart keeps")
            point = points.pop(str(index), None)
            if text is None:
                if point is not None:
                    cache.remove(point)
                continue
            if point is None:
                point = etree.Element(_C + "pt", idx=str(index))
                etree.SubElement(point, _C + "v")
                before = [p for p in cache.findall(_C + "pt") if int(p.get("idx")) < index]
                (before[-1] if before else count).addnext(point)
            point.find(_C + "v").text = text


def _line(sheet: str, area: Area) -> Iterator[Cell]:
    left, top, right, bottom = area
    if (left != right and top != bottom) or (right - left + bottom - top) > 100_000:
        raise Unsupported("a chart over a block of cells")
    for row in range(top, bottom + 1):
        for column in range(left, right + 1):
            yield sheet, row, column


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
    if kind == "s":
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


def _point(node: Any, *, number: bool) -> str | None:
    """What a chart stores for a cell: a gap where a number axis gets no number."""
    kind = node.get("t", "n")
    value = node.findtext(NAMESPACE + "v")
    if number:
        return value if kind == "n" else None
    if kind == "inlineStr":
        return "".join(node.itertext(NAMESPACE + "t")) or None
    if kind == "str" or value is None:
        return value or None
    # A label shows a number in the format of its cell.
    raise Unsupported("a chart label that is not text")
