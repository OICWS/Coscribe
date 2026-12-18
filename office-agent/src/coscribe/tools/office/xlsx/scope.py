"""Bind a workbook comparison to the parsed edit, independently of the staged output."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .blocks import Block
from .calc import NO_PREDICTIONS
from .compare import Fields, Key, describe
from .engine_objects import _text_number
from .helpers import split_sheet_ref


@dataclass
class Scope:
    before: Fields
    requested: set[Key] = field(default_factory=set)
    allowed: set[Key] = field(default_factory=set)
    charts: set[tuple[str, str]] = field(default_factory=set)
    removed: set[str] = field(default_factory=set)
    added: set[str] = field(default_factory=set)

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
        for key in self.before:
            if key[0] == sheet and key[1] in ("cell", "style", "note", "link") and key[2] in area:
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

    def checkboxes(self, op: dict[str, Any], boxes: list[Any]) -> None:
        from openpyxl.utils import get_column_letter
        from openpyxl.utils.cell import coordinate_to_tuple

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

    def _class(self, key: Key) -> str:
        sheet, kind, address = key
        if sheet in self.removed or (sheet in self.added and kind == "sheet"):
            return "requested"
        if key in self.requested:
            return "requested"
        if kind in ("chart", "series") and (sheet, address.split()[0]) in self.charts:
            return "requested"
        if kind in ("recalculated", "chart cache") or key in self.allowed:
            return "allowed_consequences"
        if sheet in self.added and kind in ("visibility", "layout", "freeze", "print", "tab_color"):
            return "allowed_consequences"
        return "collateral"

    def receipt(self, after: Fields) -> dict[str, list[str]]:
        groups: dict[str, list[str]] = {
            "requested": [],
            "allowed_consequences": [],
            "collateral": [],
        }
        absent = object()
        for key in self.before.keys() | after.keys():
            if self.before.get(key, absent) == after.get(key, absent):
                continue
            sheet, kind, address = key
            if kind == "chart cache" and key not in after and (sheet, "series", address) in after:
                # Losing the last cache is not a refresh.
                raise ValueError(f"Chart value unverified at {sheet}!{address}")
            if kind == "recalculated" and key in after and after[key][0] == "e":
                code = after[key][1]
                if code == "#ERROR!":
                    raise ValueError(
                        f"Formula value unverified at {sheet}!{address}. {NO_PREDICTIONS}"
                    )
                groups.setdefault("new_errors", []).append(f"{sheet}!{address} {code}")
                continue
            groups[self._class(key)].append(describe(key))
        for names in groups.values():
            names.sort()
        if groups["collateral"]:
            raise ValueError(
                "Excel save refused, collateral changes to " + ", ".join(groups["collateral"][:12])
            )
        return groups
