"""Rename and delete sheets with everything in the workbook that names them.

A sheet is known only by its name, in formulas, names, charts, rules, links and controls. So a
rename is made in the package before openpyxl opens it, in every part at once. A sheet to delete
first gets a private name: whatever still has that name at the end depended on the sheet."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from html import escape, unescape
from typing import Any
from urllib.parse import quote, unquote

from coscribe_xlsx import chart_places
from coscribe_xlsx.parts import rels_path, resolve_part, sheet_parts

from .helpers import split_sheet_ref

# No sheet of a user has this in its name. It never reaches a saved file.
_PRIVATE = "\ue000"
_NAME = r"""[^\s'"!(),;:+\-*/^&=<>{}\[\]%@\#]+"""
_PARTS = re.compile(
    rf""" (?P<text>"(?:[^"]|"")*")
        | (?P<quoted>'(?:[^']|'')*')!
        | \#[A-Z/0]+[!?]?
        # A structured reference, or another file with the sheet it names.
        | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\](?:{_NAME}!)?
        | (?P<plain>{_NAME}(?::{_NAME})?)! """,
    re.VERBOSE,
)
# These find a sheet by their first argument, such as INDIRECT("Sales!B2").
_BY_TEXT = {"INDIRECT", "HYPERLINK"}
_JOINED = {"", "IFERROR", "IFNA", "CONCAT", "CONCATENATE", "T"}
# These return no part of their texts: a number, or what stands beside the text they look up.
_NO_TEXT = {
    *("MATCH", "XMATCH", "SEARCH", "SEARCHB", "FIND", "FINDB", "LEN", "LENB", "ROW", "ROWS"),
    *("COLUMN", "COLUMNS", "COUNT", "COUNTA", "COUNTIF", "COUNTIFS", "SUM", "SUMIF", "SUMIFS"),
    *("SUMPRODUCT", "MIN", "MAX", "EXACT", "ISNUMBER", "ISTEXT", "ISERROR", "ISBLANK", "INDIRECT"),
}
_LOOKUPS = {"VLOOKUP", "HLOOKUP", "LOOKUP", "XLOOKUP"}
_CALLS = re.compile(
    r""" (?P<text>"(?:[^"]|"")*") | '(?:[^']|'')*' | \[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\]
        | (?P<open>(?P<call>[\w.]*)\s*[({]) | (?P<close>[)}]) | (?P<next>,) """,
    re.VERBOSE,
)
_CELL = re.compile(r"\$?[A-Za-z]{1,3}\$?\d+")
_VML_FORMULA = re.compile(r"(<\w+:Fmla(?!Macro)\w+>)([^<]*)(?=<)")
_FORMULAS = {
    *("f", "formula", "formula1", "formula2", "definedName", "sqref"),
    *("calculatedColumnFormula", "totalsRowFormula"),
}
_ATTRIBUTES = {
    *("textlink", "location", "fmlaLink", "fmlaRange", "fmlaTxbx", "fmlaGroup"),
    *("linkedCell", "listFillRange"),
}
_RELATED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
# Elements whose `sheet` is a plain name.
_SOURCES = {"worksheetSource", "rangeSet", "dataRef"}
_WITHOUT = ("xl/sharedStrings.xml", "xl/styles.xml", "xl/calcChain.xml", "xl/theme/")
# The fields of an operation that hold a range, and those that hold a formula.
_RANGES = ("source", "x", "point_labels", "link", "list")
_TEXTS = {"name": ("ref",), "conditional": ("formula", "values"), "validation": ("source",)}


def _spelled(name: str, quoted: bool = False) -> str:
    plain = re.fullmatch(r"[^\W\d][\w.]*", name) and not re.fullmatch(
        r"[A-Za-z]{1,3}\d+|[Rr]\d*(?:[Cc]\d*)?|[Cc]\d*|TRUE|FALSE", name, re.IGNORECASE
    )
    return name if plain and not quoted else "'" + name.replace("'", "''") + "'"


def _returns(call: str, at: int, last: int) -> bool | None:
    """Whether a function can return the text of its argument `at`, counted from 0. None means
    that it can return a changed text."""
    if call in ("IF", "CHOOSE"):
        return at > 0
    if call == "IFS":
        return at % 2 == 1
    if call == "SWITCH":  # The value, then pairs of a case and its result, then the default.
        return at > 0 and (at % 2 == 0 or at == last)
    if call in _NO_TEXT or (call in _LOOKUPS and at == 0):
        return False
    return True if call in _JOINED else None


@dataclass
class Address:
    """A text that can be the address INDIRECT or HYPERLINK reads."""

    start: int
    # Something stands before it in the address, or before or after it.
    led: bool = False
    joined: bool = False
    # `"#"` stands before it.
    marked: bool = False
    # A function such as LOWER or SUBSTITUTE makes another text of it.
    changed: bool = False

    def join(self, formula: str, start: int, end: int, call: str = "", at: int = 0) -> None:
        """What `&` beside `formula[start:end]`, or its place `at` in a CONCAT, adds to it."""
        left = formula[:start].rstrip()
        before = left.endswith("&") or (call.startswith("CONCAT") and at > 0)
        after = formula[end:].lstrip().startswith("&")
        # The mark of a place in this workbook is no part of a name.
        marked = before and bool(re.search(r'"#"\s*[&,]$', left))
        self.marked |= marked
        self.led |= before and not marked
        self.joined |= before or after


def text_addresses(formula: str) -> dict[int, Address]:
    """The texts that tell INDIRECT or HYPERLINK the place, by where they start. A label or a text
    that is compared only looks like one."""
    found: dict[int, Address] = {}
    # Each open call with its start, its present argument, and the texts its arguments can be.
    calls: list[tuple[str, int, int, list[tuple[int, Address]]]] = []
    for token in _CALLS.finditer(formula):
        if token["open"]:
            calls.append((token["call"].upper().rpartition(".")[2], token.start(), 0, []))
        elif not calls:
            continue
        elif token["next"]:
            call, start, at, texts = calls.pop()
            calls.append((call, start, at + 1, texts))
        elif token["text"]:
            around = formula[: token.start()].rstrip()[-1:] + formula[token.end() :].lstrip()[:1]
            if not set(around) & set("=<>"):
                call, _, at, texts = calls[-1]
                texts.append((at, text := Address(token.start())))
                text.join(formula, token.start(), token.end(), call, at)
        elif token["close"]:
            call, start, last, texts = calls.pop()
            if call in _BY_TEXT:
                found |= _places(formula, call, [text for at, text in texts if at == 0])
            elif calls:
                outer, _, place, others = calls[-1]
                for at, text in texts:
                    returned = _returns(call, at, last)
                    if returned is not False:
                        text.changed |= returned is None
                        text.joined |= call.startswith("CONCAT") and last > 0
                        text.join(formula, start, token.end(), outer, place)
                        others.append((place, text))
    return found


def _places(formula: str, call: str, texts: list[Address]) -> dict[int, Address]:
    if call == "HYPERLINK":
        # Without the mark it is a file, and `Sales!plan.xlsx` is a file name. What stands before
        # a later part can hold the mark.
        marks = any(formula.startswith('"#"', text.start) for text in texts)
        texts = [
            text
            for text in texts
            if text.marked
            or formula.startswith('"#', text.start)
            or (marks and (text.led or text.changed))
        ]
    return {text.start: text for text in texts}


def _names_a_sheet(text: str, place: Address, names: Mapping[str, str]) -> bool:
    """Whether a part of an address has the name of a sheet that gets another one."""
    for old, new in names.items():
        if old == new.casefold():
            continue
        name = re.escape(old)
        if place.changed:
            pattern = rf"(?<!\w){name}(?!\w)"
        else:  # `"Sales"&"!A1"`, or `"'"&"Sales'!A1"`
            pattern = rf"^[#']*{name}'?$|^{name}'!"
        if re.search(pattern, text.casefold()):
            return True
    return False


def renamed(formula: str, names: Mapping[str, str]) -> str:
    """`formula` with the sheets in it under their present names.

    `names` has the present name of each sheet by its old one in lower case. It can have a range
    of sheets too, such as `jan:mar`."""
    places = text_addresses(formula) if '"' in formula else {}

    def change(match: re.Match[str]) -> str:
        if text := match["text"]:
            inner = text[1:-1].replace('""', '"')
            if (
                (place := places.get(match.start()))
                and not (place.led or place.changed)
                and _PARTS.match(inner.removeprefix("#"))
            ):
                mark = "#" if inner.startswith("#") else ""
                inner = mark + renamed(inner.removeprefix("#"), names)
                return '"' + inner.replace('"', '""') + '"'
            if place and _names_a_sheet(inner, place, names):
                raise ValueError(
                    f"{formula} puts the name of a sheet together from parts, so it cannot follow "
                    "the change of that sheet. Change that formula first"
                )
            return text
        quoted, plain = match["quoted"], match["plain"]
        if not (quoted or plain):
            return match[0]
        said = quoted[1:-1].replace("''", "'") if quoted else plain
        first, colon, last = said.partition(":")
        before = ""
        cell = _CELL.fullmatch(first) or formula[: match.start()].endswith("!")
        if colon and (quoted or not cell) and said.casefold() in names:
            return names[said.casefold()] + "!"
        if colon and ((not quoted and cell) or first.casefold() not in names):
            # `Sales!A1:Sales!B2`, where `A1` belongs to the reference before. Excel quotes a
            # range of sheets whose first one has the name of a cell.
            before, first, colon, last = first + ":", last, "", ""
        new = [names.get(part.casefold(), part) for part in (first, last)]
        if new == [first, last]:
            return match[0]
        if colon:
            spelled = [_spelled(part) for part in new]
            simple = not quoted and new == spelled
            return f"{':'.join(new)}!" if simple else _spelled(":".join(new), True) + "!"
        return before + _spelled(new[0], bool(quoted)) + "!"

    return _PARTS.sub(change, formula)


def _range(ref: str, names: Mapping[str, str]) -> str:
    """A range as a tool call writes it, where a name with a space may stand without quotes."""
    sheet, cells = split_sheet_ref(ref, "")
    new = names.get(sheet.casefold(), sheet)
    return ref if new == sheet else f"{_spelled(new)}!{cells}"


def _checked(given: Any, taken: list[str]) -> str:
    name = str(given)
    if (
        not name.strip()
        or len(name) > 31
        or any(c in name for c in "[]:*?/\\" + _PRIVATE)
        or name[0] == "'"
        or name[-1] == "'"
    ):
        raise ValueError(
            f"{name!r} is not a sheet name: 1-31 characters without []:*?/\\, and no apostrophe "
            "at either end"
        )
    for other in taken:
        if other.casefold() == name.casefold():
            raise ValueError(f"A sheet {other!r} already exists")
    return name


@dataclass
class Sheets:
    """The operations of one call with every sheet under the name it has at the end."""

    ops: list[dict[str, Any]] = field(default_factory=list)
    # The present name of each sheet by the name it has in the file.
    names: dict[str, str] = field(default_factory=dict)
    # The name a deleted sheet had by its private one.
    deleted: dict[str, str] = field(default_factory=dict)

    @property
    def moved(self) -> dict[str, str]:
        return {old: new for old, new in self.names.items() if old != new}

    def readable(self, text: str) -> str:
        for private, name in self.deleted.items():
            text = text.replace(private, name)
        return text

    def _step(self, old: str, new: str) -> None:
        names = {old.casefold(): new}
        self.ops = [_with_names(op, names) for op in self.ops]
        self.names = {was: new if now == old else now for was, now in self.names.items()}


def _with_names(op: dict[str, Any], names: Mapping[str, str]) -> dict[str, Any]:
    op = dict(op)
    for key in ("sheet", "name") if op["op"] == "add_sheet" else ("sheet",):
        if key in op:
            op[key] = names.get(str(op[key]).casefold(), op[key])
    if op["op"] in ("chart", "checkboxes"):
        for key in _RANGES:
            if op.get(key):
                op[key] = _range(str(op[key]), names)
    for key in _TEXTS.get(op["op"], ()):
        value = op.get(key)
        if isinstance(value, list):
            op[key] = [renamed(v, names) if isinstance(v, str) else v for v in value]
        elif isinstance(value, str):
            op[key] = renamed(value, names)
    return op


def settle(titles: list[str], ops: list[dict[str, Any]]) -> Sheets:
    """Put each rename first. The operations before it then name the sheet as it will be."""
    sheets, present = Sheets(names={title: title for title in titles}), list(titles)
    for index, op in enumerate(ops):
        kind = op["op"]
        try:
            if kind in ("rename_sheet", "delete_sheet"):
                old = op["sheet"]
                if old not in present:
                    raise ValueError(f"No sheet {old!r}; the workbook has {present}")
                at = present.index(old)
                del present[at]
                if kind == "rename_sheet":
                    new = _checked(op["name"], present)
                    present.insert(at, new)
                else:
                    new = f"{_PRIVATE}{len(sheets.deleted) + 1}"
                    sheets.deleted[new] = old
                sheets._step(old, new)
                op = {**op, "sheet": new}
            elif kind == "add_sheet":
                present.append(_checked(op["name"], present))
        except ValueError as exc:
            raise ValueError(f"ops[{index}] ({kind}): {exc}") from None
        sheets.ops.append(op)
    return sheets


def rename(entries: dict[str, bytes], moved: Mapping[str, str]) -> None:
    """Give the sheets in the package their new names, wherever a part names them."""
    names = {old.casefold(): new for old, new in moved.items()}
    known = {title.casefold(): title for title in sheet_parts(entries)}
    _visit(entries, {**known, **names}, moved)


def users_of(entries: dict[str, bytes], sheets: Sheets) -> list[str]:
    """What in the package still uses a deleted sheet, each with its text."""
    around = _around(list(sheets.names.values()), sheets.deleted)
    gone = {private.casefold(): "" for private in sheets.deleted}
    gone |= {f"{first}:{last}".casefold(): "" for first, last in around}
    ends = {name: "" for pair in around for name in pair}
    found = _visit(dict(entries), gone, {**sheets.deleted, **ends})
    return list(dict.fromkeys(found))


def _around(order: list[str], deleted: Mapping[str, str]) -> set[tuple[str, str]]:
    """The first and last sheet of each range, such as `Jan:Mar`, with a deleted one inside."""
    pairs = set()
    for at, name in enumerate(order):
        if name in deleted:
            left = [other for other in order[:at] if other not in deleted]
            right = [other for other in order[at + 1 :] if other not in deleted]
            pairs |= {pair for a in left for b in right for pair in ((a, b), (b, a))}
    return pairs


def _visit(
    entries: dict[str, bytes], names: Mapping[str, str], wanted: Mapping[str, str]
) -> list[str]:
    from lxml import etree

    where = _Places(entries)
    # Reading a large sheet takes long, and most parts name no sheet at all.
    hints = [
        _PRIVATE if name[0] == _PRIVATE else max(re.findall(r"\w+", name) or [""], key=len)
        for name in wanted
    ]
    found = []
    for part, data in list(entries.items()):
        text = data.decode("utf-8", "replace") if part.endswith((".xml", ".vml", ".rels")) else ""
        if not part.startswith("xl/") or part.startswith(_WITHOUT):
            continue
        # openpyxl writes a letter outside ASCII as its number.
        plain = unescape(text) if "&#" in text else text
        # A link has its place as in a web address.
        plain = (unquote(plain) if part.endswith(".rels") else plain).casefold()
        if not any(hint.casefold() in plain for hint in hints):
            continue
        if part.endswith(".vml"):
            changed, new = _vml(text, names)
            found += [f"{where.of(part)} ({said})" for said in changed]
            if changed:
                entries[part] = new.encode()
            continue
        root = etree.fromstring(data)
        before = len(found)
        for node, said, put in _references(root, part):
            try:
                new = put.of(said, names)
            except ValueError as exc:
                raise ValueError(f"{where.of(part, node)}: {exc}") from None
            if new != said:
                put.to(new)
                shown = unquote(said) if part.endswith(".rels") else said
                found.append(f"{where.of(part, node)} ({shown})")
        if len(found) > before:
            entries[part] = etree.tostring(
                root, xml_declaration=True, encoding="UTF-8", standalone=True
            )
    return found


@dataclass
class _Put:
    of: Callable[[str, Mapping[str, str]], str]
    to: Callable[[str], None]


def _exact(name: str, names: Mapping[str, str]) -> str:
    return names.get(name.casefold(), name)


def _target(target: str, names: Mapping[str, str]) -> str:
    """A link to a place in this workbook, `#Sales!A1`, with or without URL escapes."""
    new = renamed(plain := unquote(target[1:]), names)
    if new == plain:
        return target
    return "#" + (quote(new, safe="!'$:,()") if "%" in target else new)


def _pivot_chart(name: str, names: Mapping[str, str]) -> str:
    """`[Book.xlsx]Sales!PivotTable1`, where the file is this workbook."""
    book, bracket, rest = name.rpartition("]")
    return book + bracket + renamed(rest, names)


def _references(root: Any, part: str) -> Iterator[tuple[Any, str, _Put]]:
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        tag = node.tag.rpartition("}")[2]

        def text(new: str, node: Any = node) -> None:
            node.text = new

        def attribute(name: str, node: Any = node) -> Callable[[str], None]:
            return lambda new: node.set(name, new)

        if tag in _FORMULAS and node.text:
            yield node, node.text, _Put(renamed, text)
        elif tag == "name" and node.text and node.getparent().tag.endswith("}pivotSource"):
            yield node, node.text, _Put(_pivot_chart, text)
        elif tag == "cfvo" and node.get("type") == "formula" and node.get("val"):
            yield node, node.get("val"), _Put(renamed, attribute("val"))
        elif node.get(_RELATED) and (tag in _SOURCES or tag == "hyperlink"):
            continue  # The sheet is in another file.
        elif tag in _SOURCES and node.get("sheet"):
            yield node, node.get("sheet"), _Put(_exact, attribute("sheet"))
        elif tag == "sheet" and part == "xl/workbook.xml":
            yield node, node.get("name"), _Put(_exact, attribute("name"))
        elif tag == "Relationship" and node.get("Target", "").startswith("#"):
            yield node, node.get("Target"), _Put(_target, attribute("Target"))
        for name in _ATTRIBUTES & set(node.keys()):
            yield node, node.get(name), _Put(renamed, attribute(name))


def _vml(text: str, names: Mapping[str, str]) -> tuple[list[str], str]:
    changed = []

    def change(match: re.Match[str]) -> str:
        new = renamed(old := unescape(match[2]), names)
        if new == old:
            return match[0]
        changed.append(old)
        return match[1] + escape(new, quote=False)

    new = _VML_FORMULA.sub(change, text)
    return changed, new


class _Places:
    """Where in the workbook something stands, in the words a person would use."""

    def __init__(self, entries: Mapping[str, bytes]) -> None:
        self._sheets = {part: title for title, part in sheet_parts(dict(entries)).items()}
        self._entries = entries
        self._owners: dict[str, str] | None = None

    def _owner(self, part: str) -> str:
        """The sheet that a chart, a drawing or a control is on, and the cell of a chart."""
        from lxml import etree

        if self._owners is None:
            self._owners = {}
            for sheet, title in self._sheets.items():
                if (rels := rels_path(sheet)) not in self._entries:
                    continue
                for rel in etree.fromstring(self._entries[rels]):
                    if rel.get("TargetMode") != "External":
                        self._owners[resolve_part(sheet, rel.get("Target", ""))] = title
                for at, _, chart in chart_places(self._entries, sheet):
                    self._owners[chart] = f"{title}!{at}"
        return self._owners.get(part, "")

    def of(self, part: str, node: Any = None) -> str:
        tag = "" if node is None else node.tag.rpartition("}")[2]
        if tag == "definedName":
            name = node.get("name", "")
            return f"name {name}" if not name.startswith("_xlnm.") else "print setup or filter"
        if part in self._sheets:
            title, parent = self._sheets[part], node.getparent()
            if parent is not None and parent.tag.endswith("}c"):
                return f"{title}!{parent.get('r')}"
            if tag == "hyperlink":
                return f"link {title}!{node.get('ref')}"
            return f"rule or sparkline on {title}"
        if part.endswith(".rels"):
            owner = part.replace("_rels/", "").removesuffix(".rels")
            return f"link on {self._sheets.get(owner) or self._owner(owner) or part}"
        kinds = {"charts": "chart", "tables": "table on", "pivotCache": "pivot table data of"}
        kind = kinds.get(part.split("/")[1], "object on")
        return f"{kind} {self._owner(part) or part}".strip()
