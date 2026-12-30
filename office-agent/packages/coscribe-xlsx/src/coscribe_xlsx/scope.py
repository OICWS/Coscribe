"""Field-level classification of a bound edit, independent of the save policy."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import zip_longest
from typing import Any

from .compare import Fields, Key, describe


@dataclass
class Differences:
    requested: list[str] = field(default_factory=list)
    allowed_consequences: list[str] = field(default_factory=list)
    collateral: list[str] = field(default_factory=list)
    unverified: dict[Key, str] = field(default_factory=dict)
    new_errors: list[str] = field(default_factory=list)
    # The keys behind `collateral`, for a writer that can say what it could not keep.
    outside: list[Key] = field(default_factory=list)


# Settings of the printer, the program or the note boxes. A save that cannot keep one still has
# every value, object and rule of the workbook.
_INCIDENTAL = {
    ("related", "comments"),
    ("related", "thumbnail"),
    ("setting", "legacyDrawing"),
    ("setting", "pageSetup"),
    ("setting", "workbookPr"),
}
# The types a source cell or a formula's result can have for each type of kept value. A report
# counts and groups a number, a text and a yes or no differently, even where they look the same.
_STORED_AS = {"n": ("n",), "s": ("s", "str"), "b": ("b",), "e": ("e",), "d": ("d", "n")}
# What a cell carries beside its value, and loses with it.
WITH_CELL = ("rich text", "cell metadata", "link text")


def _same_value(known: tuple[str, Any], sheet: str, address: str, after: Fields) -> bool:
    """Compare a kept value with its source cell, or with the saved result of its formula."""
    from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, from_excel

    kind, value = known
    cell = after.get((sheet, "cell", address), ("n", None))
    # An array formula fills cells that have a result and no formula of their own.
    if cell[0] == "f" or (sheet, "cell", address) not in after:
        cell = after.get((sheet, "recalculated", address), ("n", None))
    current = cell[1]
    if kind == "m" or current in (None, ""):
        return kind == "m" and current in (None, "")
    if cell[0] not in _STORED_AS.get(kind, ()):
        return False
    try:
        if kind == "n":
            return float(value) == float(current)
        if kind == "d":
            options = _options(after.get(("", "setting", "workbookPr")))
            epoch = CALENDAR_MAC_1904 if options.get("date1904") else CALENDAR_WINDOWS_1900
            moment = from_excel(float(current), epoch) if isinstance(current, str) else current
            return bool(value == moment)
    except (TypeError, ValueError):
        return False
    if kind == "b":
        return bool(value) == (str(current) in ("1", "True"))
    return str(value) == str(current)


# Workbook options of the program itself. The others decide what the workbook says or shows,
# such as its date system or whether its charts are hidden.
_PROGRAM = {
    *("codeName", "filterPrivacy", "backupFile", "promptedSolutions", "publishItems"),
    *("hidePivotFieldList", "showPivotChartFilter", "showInkAnnotation", "checkCompatibility"),
    *("showBorderUnselectedTables", "saveExternalLinkValues", "autoCompressPictures"),
    *("allowRefreshQuery", "updateLinks"),
}


def _tips(links: Any) -> list[str]:
    """What a link says under the pointer. Unlike its shown text, it is not the cell's value."""
    return [link["tooltip"] for link in links or () if link.get("tooltip")]


def _options(value: Any) -> dict[str, Any]:
    return {k: v for part in value or () for k, v in part[1].items() if k not in _PROGRAM}


def _controls(value: Any) -> list[Any]:
    """The form controls in a sheet's old-style drawing, which also holds the boxes of notes."""
    if isinstance(value, dict):
        value = tuple(value.values())
    if not isinstance(value, (tuple, list)):
        return []
    if value and isinstance(value[0], str) and value[0].endswith("}shape"):
        kinds = [part[1].get("ObjectType") for part in value[3] if part[0].endswith("}ClientData")]
        return [] if kinds == ["Note"] else [value]
    return [shape for part in value for shape in _controls(part)]


# What openpyxl writes into a picture or a chart frame that it writes anew. Anything else that
# was not there before is an edit, such as another name, a line or an effect.
_WRITTEN = {
    "cNvPr": {"id": r"\d+", "name": r"(Image|Chart) \d+", "descr": "Picture"},
    "blip": {"cstate": "print"},
    "prstGeom": {"prst": "rect"},
    "prstDash": {"val": "solid"},
    **dict.fromkeys(("cNvPicPr", "clientData", "spPr", "stretch", "fillRect", "ln"), {}),
}
Marks = set[tuple[str, str, str]]


def _hides(marks: Marks) -> set[str]:
    return {
        setting
        for _, setting, value in marks
        if (setting == "hidden" and value not in ("0", "false"))
        or (setting == "fPrintsWithSheet" and value not in ("1", "true"))
    }


def _only_lost(old: Marks, new: Marks) -> bool:
    """Whether a drawing lost no more than its look, and gained only what a writer adds."""
    return _hides(old) == _hides(new) and all(
        re.fullmatch(_WRITTEN.get(tag, {}).get(name, "(?!)"), value)
        if name
        else tag in _WRITTEN and not value
        for tag, name, value in new - old
    )


def _frame_marks(frame: Any) -> Marks:
    return {("cNvPr", k, v) for part in frame or () for k, v in part.items()}


def _picture_marks(value: Any) -> Marks:
    found: Marks = set()

    def visit(node: Any) -> None:
        tag, attributes, text, children = node
        tag = tag.rpartition("}")[2]
        found.add((tag, "", text or ""))
        found.update((tag, k, v) for k, v in attributes.items() if isinstance(v, str))
        for child in children:
            visit(child)

    for item in value or ():
        visit(item)
    return found


def _printed(value: Any) -> list[Any]:
    """The header and footer text with the settings that choose which of it prints."""
    fit = {"scaleWithDoc", "alignWithMargins"}
    parts = [({k: v for k, v in part[1].items() if k not in fit}, part[3]) for part in value or ()]
    return [part for part in parts if any(part)]


def _without_extensions(node: Any) -> Any:
    return (*node[:3], tuple(child for child in node[3] if not child[0].endswith("}extLst")))


# Everything a drawing can hold besides a picture. Each has text, lines or parts of its own.
_DRAWN = {"sp", "cxnSp", "grpSp", "graphicFrame", "contentPart", "AlternateContent"}


def _picture(value: Any) -> list[Any] | None:
    """Where a picture stands and which files it shows, without its names and effects.

    None when the object is anything but a picture."""
    found: list[Any] = []
    kinds: set[str] = set()

    def visit(node: Any, inside: bool) -> None:
        tag, attributes, text, children = node
        name = tag.rpartition("}")[2]
        kinds.add(name)
        inside = inside or name in ("from", "to", "ext", "pos", "srcRect", "xfrm")
        if inside and (attributes or text):
            found.append((name, attributes, text))
        found.extend(value for value in attributes.values() if not isinstance(value, str))
        for child in children:
            visit(child, inside)

    for item in value or ():
        visit(item, False)
    return found if "pic" in kinds and kinds.isdisjoint(_DRAWN) else None


@dataclass
class Scope:
    before: Fields
    requested: set[Key] = field(default_factory=set)
    allowed: set[Key] = field(default_factory=set)
    charts: set[tuple[str, str]] = field(default_factory=set)
    removed: set[str] = field(default_factory=set)
    added: set[str] = field(default_factory=set)

    def request_cell(self, sheet: str, cell: str, field: str) -> bool:
        """Bind one original cell field. A missing target grants no permission."""
        from openpyxl.utils.cell import coordinate_to_tuple

        if not sheet.strip() or not re.fullmatch(r"[a-zA-Z]{1,3}[1-9][0-9]{0,6}", cell):
            raise ValueError("Expected a sheet and one A1 cell address")
        cell = cell.upper()
        row, column = coordinate_to_tuple(cell)
        if row > 1048576 or column > 16384 or field not in ("value", "style"):
            raise ValueError("Expected a valid Excel cell and field")
        if not any(
            (sheet, kind, cell) in self.before for kind in ("cell", "style", "note", "link")
        ):
            return False
        self.requested.add((sheet, "cell" if field == "value" else "style", cell))
        return True

    def classify(self, key: Key, after: Fields) -> str:
        """Classify a field for preservation scoring, including unchanged fields."""
        sheet, kind, address = key
        if kind == "chart cache" and key not in after and (sheet, "series", address) in after:
            return "unverified"
        if sheet in self.removed or (sheet in self.added and kind == "sheet"):
            return "requested"
        if key in self.requested:
            return "requested"
        if kind in ("chart", "series", "chart frame", "chart part", "chart number format") and (
            (sheet, address.split()[0]) in self.charts
        ):
            return "requested"
        if kind in ("recalculated", "chart cache") or key in self.allowed:
            return "allowed_consequences"
        # A new value replaces the runs inside the old one.
        if kind in WITH_CELL and (sheet, "cell", address) in self.requested:
            kept = kind != "link text" or _tips(self.before.get(key)) == _tips(after.get(key))
            return "allowed_consequences" if kept else "collateral"
        # The report has to read the same range as before.
        if (
            kind == "pivot data"
            and (self.before.get(key) or ())[:2] == (after.get(key) or ())[:2]
            and self._refreshed(after.get(key), after)
        ):
            return "allowed_consequences"
        if kind == "sheet order":
            old, new = self.before.get(key, ()), after.get(key, ())
            # Adding or removing a sheet is reported by name. Only a move is a change here.
            moved = [s for s in old if s in new] != [s for s in new if s in old]
            return "collateral" if moved else "allowed_consequences"
        if kind == "active sheet" and set(self.before.get(key, ())) & self.removed:
            return "allowed_consequences"
        if kind == "table format" and (sheet, "table", address) in self.requested:
            return "allowed_consequences"
        if sheet in self.added and kind in ("visibility", "layout", "freeze", "print", "tab_color"):
            return "allowed_consequences"
        return "collateral"

    def _refreshed(self, data: Any, after: Fields) -> bool:
        """Whether the kept rows are the source rows as they stand after a requested change."""
        from openpyxl.utils import get_column_letter, range_boundaries
        from openpyxl.utils.cell import coordinate_to_tuple

        if not data or not data[1]:
            return False
        sheet, area, rows = data
        wanted = (sheet, "cell")
        left, top, right, bottom = (int(edge or 0) for edge in range_boundaries(area))
        # A source can be whole columns, so look at the records and the request, not at its cells.
        if len(rows) != bottom - top or any(len(row) != right - left + 1 for row in rows):
            return False
        asked = (coordinate_to_tuple(at) for on, kind, at in self.requested if (on, kind) == wanted)
        if not any(top <= row <= bottom and left <= column <= right for row, column in asked):
            return False
        return all(
            _same_value(known, sheet, f"{get_column_letter(left + column)}{top + number}", after)
            for number, row in enumerate(rows, 1)
            for column, known in enumerate(row)
        )

    def incidental(self, key: Key, after: Fields) -> bool:
        """Whether losing this change to a writer's limits leaves the content whole.

        A writer names these and still saves. Every other change outside the scope means that
        content or a rule is gone, including any setting this list does not know.
        """
        _, kind, address = key
        old, new = self.before.get(key), after.get(key)
        if kind == "active sheet":
            return True
        if kind == "chart frame":
            pairs = zip_longest(old or (), new or ())
            return all(_only_lost(_frame_marks(a), _frame_marks(b)) for a, b in pairs)
        if kind == "document property":
            # A writer drops a property or adds its own. It never has a reason to reword one.
            return old is None or new is None
        if (kind, address) == ("setting", "workbookPr"):
            return _options(old) == _options(new)
        if (kind, address) == ("setting", "legacyDrawing") and _controls(old) != _controls(new):
            return False
        if (kind, address) in _INCIDENTAL:
            # Without its drawing a note or a form control has lost its box, not its look.
            return address not in ("legacyDrawing", "comments") or new is not None
        if (kind, address) == ("setting", "headerFooter"):
            return _printed(old) == _printed(new)
        if kind == "pivot layout":
            # Only display options of newer versions may go. A total or a field may not change.
            return old is not None and new == [_without_extensions(report) for report in old]
        # A picture is written anew. It has to be the same picture, cropped and placed the same.
        picture = _picture(old) if kind == "object" else None
        return (
            picture is not None
            and picture == _picture(new)
            and _only_lost(_picture_marks(old), _picture_marks(new))
        )

    def differences(self, after: Fields, *, verified_caches: bool = False) -> Differences:
        """Compare every field, retaining uncertainty alongside collateral changes.

        Only the writer that just checked its staged calculations and chart caches
        can attest to their values. Read-only callers cannot infer this from a ZIP.
        """
        # A cell-only chart target cannot select between distinct placements.
        for sheet, at in self.charts:
            first = (sheet, "chart", f"{at}@1")
            if first in self.before or first in after:
                raise ValueError(f"Several charts at {sheet}!{at}. Choose one chart first.")
        report = Differences()
        groups = {
            "requested": report.requested,
            "allowed_consequences": report.allowed_consequences,
            "collateral": report.collateral,
        }
        # A stale cache can be byte-identical after an input changed. Only
        # the app's dependency analysis can establish that it is still valid.
        uncertain = not verified_caches and self.before != after
        absent = object()
        # Classify a dropped cache before the unordered diff sees its former value.
        for (sheet, kind, address), value in after.items():
            if kind == "cell" and value[0] == "f":
                cache = (sheet, "recalculated", address)
                if cache not in after:
                    report.unverified[cache] = "missing_formula_cache"
        for key in self.before.keys() | after.keys():
            sheet, kind, address = key
            if uncertain and kind in ("recalculated", "chart cache") and key in after:
                report.unverified[key] = "unchecked_cache"
            if self.before.get(key, absent) == after.get(key, absent):
                continue
            # A newly stored error is observable even when the cache is unverified.
            if kind == "recalculated" and key in after and after[key][0] == "e":
                code = after[key][1]
                if code == "#ERROR!":
                    report.unverified.setdefault(key, "unknown_formula_error")
                    continue
                report.new_errors.append(f"{sheet}!{address} {code}")
                continue
            if key in report.unverified:
                continue
            group = self.classify(key, after)
            # The chart or the freeze is on the list already.
            if kind in ("chart frame", "chart part") and group == "requested":
                continue
            if kind == "setting" and address in ("panes", "selection"):
                frozen = (sheet, "freeze", "")
                if self.before.get(frozen, absent) != after.get(frozen, absent):
                    continue
            if group == "unverified":
                report.unverified[key] = "missing_chart_cache"
                continue
            groups[group].append(describe(key))
            if group == "collateral":
                report.outside.append(key)
        for names in (*groups.values(), report.new_errors):
            names.sort()
        report.outside.sort()
        return report
