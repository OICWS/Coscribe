"""Bind a workbook comparison to the parsed edit, independently of the staged output."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from coscribe_xlsx import UNTYPED_KINDS, WITH_CELL, Fields, describe
from coscribe_xlsx import Scope as ComparisonScope

from .blocks import Block
from .calc import NO_PREDICTIONS
from .engine_objects import _text_number
from .helpers import split_sheet_ref


class Scope(ComparisonScope):
    """Bind app operations and enforce the writer’s refusal policy."""

    # What the save drops although nobody asked: content, which sends it to a copy.
    lost: list[str]

    def cells(self, blocks: list[Block]) -> None:
        from datetime import date

        from openpyxl.utils import get_column_letter
        from openpyxl.worksheet.cell_range import CellRange

        anchors = {
            (sheet, ref.partition(":")[0]): ref
            for sheet, kind, ref in self.before
            if kind == "merge"
        }
        for block in blocks:
            name = block.sheet
            if (name, "sheet", "") not in self.before:
                self.added.add(name)
            for i, row in enumerate(block.cells, block.row):
                end = block.fill_down_to if i == block.row + len(block.cells) - 1 else None
                for j, cell in enumerate(row, block.col):
                    col = get_column_letter(j)
                    self.allowed.add((name, "width", col))
                    for r in range(i, (end or i) + 1):
                        address = f"{col}{r}"
                        self.requested.add((name, "cell", address))
                        copied = block.like is not None or block.like_row is not None or r != i
                        if cell.style or copied:
                            self.requested.add((name, "style", address))
                            if ref := anchors.get((name, address)):
                                sides = None if copied else cell.style.get("border", {})
                                self._merge_edges(name, CellRange(ref), sides)
                        elif isinstance(cell.value, date):
                            self.allowed.add((name, "style", address))
                        if cell.note and r == i:
                            self.requested.add((name, "note", address))
                            self._boxes(name)

    def controls(self, sheets: Iterable[str]) -> None:
        for sheet in sheets:
            self._boxes(sheet)

    def _boxes(self, sheet: str) -> None:
        # Notes and check boxes share one drawing, which is written anew with either.
        for kind, address in (
            ("related", "comments"),
            ("related", "ctrlProp"),
            ("setting", "legacyDrawing"),
            ("setting", "AlternateContent"),
            ("setting", "controls"),
        ):
            self.allowed.add((sheet, kind, address))

    def _sheet(self, op: dict[str, Any]) -> None:
        kind = op["op"]
        if kind in ("rename_sheet", "delete_sheet"):
            # Peer reports on other sheets also refer to the changed sheet.
            for key, peers in self.before.items():
                if key[1] == "pivot cache":
                    self.before[key] = frozenset(
                        (op["name"] if sheet == op["sheet"] else sheet, report)
                        for sheet, report in peers
                        if kind == "rename_sheet" or sheet != op["sheet"]
                    )
        if kind == "delete_sheet":
            self.removed.add(op["sheet"])
        elif kind == "add_sheet":
            self.added.add(op["name"])
        else:
            old, new = op["sheet"], op["name"]
            self.requested = {(new if s == old else s, k, a) for s, k, a in self.requested}
            self.allowed = {(new if s == old else s, k, a) for s, k, a in self.allowed}
            self.charts = {(new if s == old else s, at) for s, at in self.charts}
            if old in self.added:
                self.added.remove(old)
                self.added.add(new)
                return
            self.before = {
                (new if s == old else s, k, a): v for (s, k, a), v in self.before.items()
            }
            for key in (("", "sheet order", ""), ("", "active sheet", "")):
                if key in self.before:
                    names = (new if s == old else s for s in self.before[key])
                    self.before[key] = type(self.before[key])(names)
            self.before[old, "sheet", ""] = self.before.pop((new, "sheet", ""), True)
            self.requested.update({(old, "sheet", ""), (new, "sheet", "")})

    def _range(self, op: dict[str, Any]) -> None:
        from openpyxl.worksheet.cell_range import CellRange, MultiCellRange

        kind, sheet = op["op"], op["sheet"]
        if kind == "conditional":
            label = f"{MultiCellRange(op['range'])} #"
            i = 1
            while (sheet, "rule", f"{label}{i}") in self.before or (
                sheet,
                "rule",
                f"{label}{i}",
            ) in self.requested:
                i += 1
            self.requested.add((sheet, "rule", f"{label}{i}"))
        else:
            area = CellRange(op["range"])
            self.requested.add((sheet, kind, str(area)))
            if kind == "merge":
                self._merge(sheet, area, op.get("undo", False))

    def _merge(self, sheet: str, area: Any, undo: bool) -> None:
        from openpyxl.utils import get_column_letter

        # The first cell keeps its text, so only the others may lose what goes with theirs.
        first = f"{get_column_letter(area.min_col)}{area.min_row}"
        for key in self.before:
            if key[0] == sheet and key[1] in ("cell", "style", "note", "link") and key[2] in area:
                self.allowed.add(key)
            if key[0] == sheet and key[1] in WITH_CELL and key[2] in area:
                if not undo and key[2] != first:
                    self.allowed.add(key)
        if not undo:
            self._merge_edges(sheet, area)

    def _merge_edges(self, sheet: str, area: Any, sides: Iterable[str] | None = None) -> None:
        from openpyxl.utils import get_column_letter

        # Reloading propagates the anchor's border to cells on the corresponding edge.
        # Merging or copying a whole style can supply borders on all four sides.
        for side in ("top", "bottom", "left", "right"):
            if sides is None or side in sides:
                for row, col in getattr(area, side):
                    if (row, col) != (area.min_row, area.min_col):
                        self.allowed.add((sheet, "style", f"{get_column_letter(col)}{row}"))

    def _dimensions(self, op: dict[str, Any]) -> None:
        from openpyxl.utils import column_index_from_string, get_column_letter

        kind, name = op["op"], op["sheet"]
        first, _, last = str(op[kind]).partition(":")
        if kind == "rows":
            for row in range(int(first), int(last or first) + 1):
                self.requested.add((name, "row", str(row)))
            return
        start, stop = column_index_from_string(first), column_index_from_string(last or first)
        for n in range(start, stop + 1):
            column = get_column_letter(n)
            if "width" in op:
                self.requested.add((name, "width", column))
            if "hidden" in op:
                self.requested.add((name, "column", column))

    def _chart(self, op: dict[str, Any]) -> None:
        from openpyxl.worksheet.cell_range import CellRange

        name = op["sheet"]
        at = str(op.get("at", "")).replace("$", "").upper()
        if at:
            self.charts.add((name, at))
        else:
            self.charts.update((s, a) for s, k, a in self.before if s == name and k == "chart")
        # Chart creation converts numeric text in plotted data, including percentages.
        for ref in ("source", "x"):
            if not op.get(ref):
                continue
            source, cells = split_sheet_ref(op[ref], name)
            area = CellRange(cells)
            for key, value in self.before.items():
                if key[0] == source and key[1] == "cell" and _text_number(value[1]):
                    if key[2] in area:
                        self.allowed.update({key, (source, "style", key[2])})

    def operations(self, ops: list[dict[str, Any]]) -> None:
        for op in ops:
            kind = op["op"]
            if kind in ("add_sheet", "rename_sheet", "delete_sheet"):
                self._sheet(op)
            elif kind in ("conditional", "validation", "merge"):
                self._range(op)
            elif kind in ("rows", "cols"):
                self._dimensions(op)
            elif kind in ("chart", "delete_chart"):
                self._chart(op)
            elif kind == "name":
                self.requested.add(("", "name", op["name"]))
            elif kind != "checkboxes":
                self.requested.add((op["sheet"], kind, ""))
                if kind == "print":
                    self.allowed.add((op["sheet"], "setting", "sheetPr"))

    def checkboxes(self, op: dict[str, Any], boxes: list[Any]) -> None:
        from openpyxl.utils import get_column_letter
        from openpyxl.utils.cell import coordinate_to_tuple

        self._boxes(op["sheet"])
        for box in boxes:
            address = f"{get_column_letter(box.col + 1)}{box.row + 1}"
            self.requested.add((op["sheet"], "style", address))
        for target in ("link", "list"):
            if not op.get(target):
                continue
            name, start = split_sheet_ref(op[target], op["sheet"])
            row, col = coordinate_to_tuple(start.replace("$", ""))
            count = 1
            if op.get("list"):
                count = (4 if target == "link" else 1) + int(bool(op.get("list_with")))
            for j in range(col, col + count):
                letter = get_column_letter(j)
                if target == "link" and op.get("list"):
                    self.allowed.update({(name, "column", letter), (name, "width", letter)})
                for i in range(row, row + len(boxes)):
                    self.requested.add((name, "cell", f"{letter}{i}"))

    def receipt(self, after: Fields) -> dict[str, list[str]]:
        report = self.differences(after, verified_caches=True)
        for (sheet, _, address), reason in report.unverified.items():
            if reason == "missing_chart_cache":
                raise ValueError(f"Chart value unverified at {sheet}!{address}")
            raise ValueError(f"Formula value unverified at {sheet}!{address}. {NO_PREDICTIONS}")
        typed = sorted(describe(key) for key in report.outside if key[1] not in UNTYPED_KINDS)
        if typed:
            raise ValueError("Excel save refused, collateral changes to " + ", ".join(typed[:12]))
        incidental = [key for key in report.outside if self.incidental(key, after)]
        self.lost = [describe(key) for key in report.outside if key not in incidental]
        groups = {
            "requested": report.requested,
            "allowed_consequences": report.allowed_consequences,
            "collateral": self.lost,
        }
        if incidental:
            groups["not_kept"] = [describe(key) for key in incidental]
        if report.new_errors:
            groups["new_errors"] = report.new_errors
        return groups
