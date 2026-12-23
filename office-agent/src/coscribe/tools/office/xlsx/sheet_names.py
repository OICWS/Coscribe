"""Rename and delete sheets with everything in the workbook that names them.

A sheet is known only by its name, in formulas, names, charts, rules, links and controls. So a
rename is made in the package before openpyxl opens it, in every part at once. A sheet to delete
first gets a private name: whatever still has that name at the end depended on the sheet."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from html import escape, unescape
from typing import Any
from urllib.parse import quote, unquote

from coscribe_xlsx import chart_places
from coscribe_xlsx.parts import rels_path, resolve_part, sheet_parts

from .helpers import split_sheet_ref
from .text_addresses import (
    HYPERLINK,
    PARTS,
    READERS,
    Address,
    by_name,
    folded,
    joins_a_table,
    makes_a_table,
    plain,
    resolved,
    sheet_from_cells,
    spells,
    tables_in,
    text_addresses,
    with_names,
)

# No sheet of a user has this in its name. It never reaches a saved file.
_PRIVATE = "\ue000"
_CELL = re.compile(r"\$?[A-Za-z]{1,3}\$?\d+")
# One without a space, except in quotes or brackets: `sales!a:a`, `sales!plan[my column]`.
_ADDRESS = re.compile(r"""\s*(?P<sheet>[^!]*)!(?P<cells>(?:'[^']*'|\[[^\]]*\]|[^\s'\[])*)\s*""")
_VML_FORMULA = re.compile(r"(<(?:[^\s<>/:!?]+:)?Fmla(?!Macro)\w+(?:\s[^>]*)?>)([^<]*)(?=<)")
_FORMULAS = {
    *("f", "formula", "formula1", "formula2", "definedName", "sqref"),
    *("calculatedColumnFormula", "totalsRowFormula"),
}
_ATTRIBUTES = {
    *("textlink", "location", "fmlaLink", "fmlaRange", "fmlaTxbx", "fmlaGroup"),
    *("linkedCell", "listFillRange"),
}
_BY_TEXT = re.compile(rb"INDIRECT|HYPERLINK", re.IGNORECASE)
# Formulas that stand for those in the cells of a table.
_WITH_RESULTS = {"calculatedColumnFormula", "totalsRowFormula"}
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


def _names_a_sheet(place: Address, names: Mapping[str, str]) -> bool:
    """Whether a text in an address, or a few together, have the name of a sheet that gets another
    one."""
    parts = [plain(part) for part in place.parts]
    for old, new in names.items():
        if old == new.casefold():
            continue
        name = re.escape(old)
        if place.changed:
            # A short name such as `A` stands in many addresses.
            pattern = name if len(old) > 2 else rf"(?<!\w){name}(?!\w)"
        else:  # `"Sales"&"!A1"`, or `"'"&"Sales'!A1"`
            pattern = rf"^[#']*{name}'?$|^{name}'!"
            if "" in parts:  # Perhaps nothing stands before it, as in `""&"Sales!A1"`.
                pattern += rf"|^{name}!"
        if re.search(pattern, plain(place.text)) or spells(parts, old):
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
                and PARTS.match(inner.removeprefix("#"))
            ):
                mark = "#" if inner.startswith("#") else ""
                inner = mark + renamed(inner.removeprefix("#"), names)
                return '"' + inner.replace('"', '""') + '"'
            if place and _names_a_sheet(place, names):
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

    return PARTS.sub(change, formula)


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
    # The tables on the deleted sheets, in lower case.
    tables: set[str] = field(default_factory=set)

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
    _refuse_sheets_from_cells(entries, [old for old, new in names.items() if old != new.casefold()])
    known = {title.casefold(): title for title in sheet_parts(entries)}
    _visit(entries, {**known, **names}, moved)


def _refuse_sheets_from_cells(entries: dict[str, bytes], old: list[str]) -> None:
    """Refuse where a name, a rule or a list can take one of the sheets from a cell. The result of
    a formula in a cell is compared after the change, but nothing shows what these find."""
    from lxml import etree

    if not old:
        return  # Excel reads a name in any case.
    where = _Places(entries)
    names, cells = _defined(entries), _Cells(entries)
    others = {title.casefold() for title in sheet_parts(entries)} - set(old)
    whole = []
    for part, data in entries.items():
        if not part.endswith(".xml") or part.startswith(_WITHOUT) or not _BY_TEXT.search(data):
            continue
        for node, said, put in _references(etree.fromstring(data), part):
            # The result of a HYPERLINK is its label, which does not show where it leads.
            seen = not _shows_no_result(node) and not HYPERLINK.search(said)
            if put.of is not renamed or seen:
                continue
            full = with_names(said, names)
            how = sheet_from_cells(full) if _shows_no_result(node) else ""
            if how and (known := resolved(full, cells.of(part))) is not None:
                gone = {sheet: _PRIVATE for sheet in old}
                found = next((text for text in known if renamed(text, gone) != text), None)
                if found and how == "whole":
                    raise ValueError(
                        f"{where.of(part, node)}: {said} takes the address {found!r} from a cell. "
                        "Change that text first"
                    )
                how = how if found else ""
            if how == "part":
                raise ValueError(
                    f"{where.of(part, node)}: {said} puts the name of a sheet together from parts "
                    "or takes it from a cell, and has no result that shows whether it still finds "
                    "the same cells. Change that formula first"
                )
            if full != said:
                try:
                    renamed(full, {sheet: _PRIVATE for sheet in old})  # Only to find the parts.
                except ValueError as exc:
                    raise ValueError(f"{where.of(part, node)}: {exc}") from None
            shown = {text.text for text in text_addresses(said).values()}
            for text in text_addresses(full).values() if full != said else ():
                if text.text not in shown and _may_name(text.text, old, others):
                    raise ValueError(
                        f"{where.of(part, node)}: {said} takes the address {text.text!r} from a "
                        "name, where it cannot follow the sheet. Change that name first"
                    )
            whole += [f"{where.of(part, node)}: {said}"] if how else []
    if whole and (held := next(_addresses_in_cells(entries, old, others), None)):
        raise ValueError(
            f"{whole[0]} takes an address from a cell, and a cell has the address {held!r}. "
            "Change that text first"
        )


class _Cells:
    """The texts of single cells, for an address that a formula takes from them."""

    def __init__(self, entries: Mapping[str, bytes]) -> None:
        self._entries = entries
        self._parts = {name.casefold(): part for name, part in sheet_parts(dict(entries)).items()}
        self._texts: dict[str, dict[str, str | None]] = {}
        self._shared: list[str] | None = None

    def of(self, part: str) -> Callable[[str, str], str | None]:
        """A reader for the formulas in `part`, where A1 without a sheet is on its own."""

        def read(sheet: str, address: str) -> str | None:
            # Without $ it is another cell at each place that uses the formula.
            source = self._parts.get(sheet.casefold(), "") if sheet else part
            if address.count("$") < 2 or source not in self._parts.values():
                return None
            if source not in self._texts:
                self._texts[source] = self._read(source)
            return self._texts[source].get(address.replace("$", "").upper(), "")

        return read

    def _read(self, part: str) -> dict[str, str | None]:
        from lxml import etree

        if self._shared is None:
            table = self._entries.get("xl/sharedStrings.xml")
            items = etree.fromstring(table).iter("{*}si") if table else ()
            self._shared = [_shown(item) for item in items]
        texts: dict[str, str | None] = {}
        for cell in etree.fromstring(self._entries[part]).iter("{*}c"):
            kind, value = cell.get("t", "n"), cell.findtext("{*}v") or ""
            text: str | None = None
            if cell.find("{*}f") is not None:
                pass  # Its result can change.
            elif kind == "s":
                text = self._shared[int(value)]
            elif kind == "inlineStr":
                text = _shown(cell.find("{*}is"))
            elif kind == "str" or (kind == "n" and re.fullmatch(r"-?\d{0,15}", value)):
                text = value
            texts[cell.get("r", "")] = text
        return texts


def _shown(item: Any) -> str:
    """The text of a cell without the reading aids that can stand beside it."""
    return "".join(
        node.text or "" for node in item.iter("{*}t") if not node.getparent().tag.endswith("}rPh")
    )


def _defined(entries: Mapping[str, bytes]) -> dict[str, list[str]]:
    from lxml import etree

    book = etree.fromstring(entries["xl/workbook.xml"]).iter("{*}definedName")
    return by_name((node.get("name", ""), node.text or "") for node in book)


def _shows_no_result(node: Any) -> bool:
    return _local(node) not in _WITH_RESULTS and not node.getparent().tag.endswith("}c")


def _may_name(text: str, sheets: list[str], others: set[str]) -> bool:
    """Whether the text can be the address, or the end of one, on one of the sheets."""
    if not (found := _ADDRESS.fullmatch(plain(text).removeprefix("#"))):
        return False
    sheet = found["sheet"].strip("'")
    return any(folded(old).endswith(folded(sheet)) for old in sheets) or bool(
        found["cells"] and sheet not in others
    )


def _addresses_in_cells(
    entries: Mapping[str, bytes], sheets: list[str], others: set[str]
) -> Iterator[str]:
    return (text for text in _texts_in_cells(entries) if _may_name(text, sheets, others))


def _texts_in_cells(entries: Mapping[str, bytes]) -> Iterator[str]:
    from lxml import etree

    for part, data in entries.items():
        if part == "xl/sharedStrings.xml" or part.startswith("xl/worksheets/sheet"):
            for node in etree.fromstring(data).iter("{*}si", "{*}is", "{*}v"):
                yield "".join(node.itertext())


def users_of(entries: dict[str, bytes], sheets: Sheets) -> list[str]:
    """What in the package still uses a deleted sheet, each with its text."""
    around = _around(list(sheets.names.values()), sheets.deleted)
    gone = {private.casefold(): "" for private in sheets.deleted}
    gone |= {f"{first}:{last}".casefold(): "" for first, last in around}
    ends = {name: "" for pair in around for name in pair}
    found = _visit(dict(entries), gone, {**sheets.deleted, **ends})
    found += _users_of_tables(entries, sheets.tables - set(tables(entries).values()))
    return list(dict.fromkeys(found))


def tables(entries: Mapping[str, bytes]) -> dict[str, str]:
    """The name of each table by its part, in lower case, as Excel compares them."""
    from lxml import etree

    return {
        part: etree.fromstring(data).get("displayName", "").casefold()
        for part, data in entries.items()
        if part.startswith("xl/tables/") and part.endswith(".xml")
    }


def tables_on(entries: Mapping[str, bytes], sheets: Iterable[str]) -> set[str]:
    from lxml import etree

    parts, names, found = sheet_parts(dict(entries)), tables(entries), set()
    for sheet in sheets:
        if links := entries.get(rels_path(parts[sheet])):
            for link in etree.fromstring(links):
                found.add(names.get(resolve_part(parts[sheet], link.get("Target", "")), ""))
    return found - {""}


def _users_of_tables(entries: Mapping[str, bytes], gone: set[str]) -> list[str]:
    from lxml import etree

    if not gone:
        return []
    where, names, cells = _Places(entries), _defined(entries), _Cells(entries)
    found = []
    held = None
    for part, data in entries.items():
        kinds = (".xml", ".rels")
        if not part.startswith("xl/") or not part.endswith(kinds) or part.startswith(_WITHOUT):
            continue
        root = etree.fromstring(data)
        for node in root.iter("{*}worksheetSource"):
            if node.get("name", "").casefold() in gone and not node.get(_RELATED):
                found.append(f"{where.of(part, node)} ({node.get('name')})")
        for node, said, put in _references(root, part):
            if put.of not in (renamed, _target):
                continue
            uses = tables_in(unquote(said) if put.of is _target else said) & gone
            if not uses and READERS.search(said):
                full = with_names(said, names)
                for text in text_addresses(full).values():
                    parts = [plain(one).strip() for one in text.parts]
                    uses |= tables_in(text.text) & gone
                    uses |= {table for table in gone if spells(parts, table)}
                known = resolved(full, cells.of(part))
                if known is not None:
                    uses |= {table for text in known for table in tables_in(text)} & gone
                elif not uses and (makes_a_table(full) or joins_a_table(full, gone)):
                    uses = gone
                elif not uses and sheet_from_cells(full):
                    held = _tables_in_cells(entries, gone) if held is None else held
                    uses = held
            if uses:
                found.append(f"{where.of(part, node)} ({said})")
    return found


def _tables_in_cells(entries: Mapping[str, bytes], gone: set[str]) -> set[str]:
    """The tables that a text in a cell can name, whole or by the end of an address."""
    texts = {folded(text) for text in _texts_in_cells(entries)}
    begins = tuple({text.partition("[")[0] for text in texts if "[" in text})
    return {table for table in gone if folded(table) in texts or folded(table).endswith(begins)}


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
        if not part.startswith("xl/") or part.startswith(_WITHOUT):
            continue
        if not part.endswith((".xml", ".vml", ".rels")):
            continue
        if part.endswith(".vml"):
            changed, entries[part] = _vml(data, names)
            found += [f"{where.of(part)} ({said})" for said in changed]
            continue
        text = data.decode("utf-8", "replace")
        # openpyxl writes a letter outside ASCII as its number.
        plain = unescape(text) if "&#" in text else text
        # A link has its place as in a web address.
        plain = (unquote(plain) if part.endswith(".rels") else plain).casefold()
        # INDIRECT and HYPERLINK can put a name together from parts.
        if not (any(hint.casefold() in plain for hint in hints) or READERS.search(plain)):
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


def _vml_nodes(data: bytes) -> tuple[Any, list[Any]] | None:
    """The drawing and its elements that hold a reference. The prefix of their namespace can be
    any. None where the drawing is no correct XML, which Excel reads all the same."""
    from lxml import etree

    try:
        root = etree.fromstring(data)
    except etree.XMLSyntaxError:
        return None
    nodes = [node for node in root.iter("{*}*") if re.match("Fmla(?!Macro)", _local(node))]
    return root, nodes


def _local(node: Any) -> str:
    return str(node.tag).rpartition("}")[2]


def vml_formulas(data: bytes) -> list[str]:
    """The references that the controls in a VML drawing hold."""
    if found := _vml_nodes(data):
        return ["".join(node.itertext()) for node in found[1]]
    text = data.decode("utf-8", "replace")
    return [unescape(match[2]) for match in _VML_FORMULA.finditer(text)]


def _vml(data: bytes, names: Mapping[str, str]) -> tuple[list[str], bytes]:
    changed = []

    def follow(old: str) -> str:
        if (new := renamed(old, names)) != old:
            changed.append(old)
        return new

    if not (found := _vml_nodes(data)):

        def change(match: re.Match[str]) -> str:
            new = follow(old := unescape(match[2]))
            return match[0] if new == old else match[1] + escape(new, quote=False)

        return changed, _VML_FORMULA.sub(change, data.decode("utf-8", "replace")).encode()

    from lxml import etree

    root, nodes = found
    for node in nodes:
        new = follow(old := "".join(node.itertext()))
        if new != old:
            del node[:]
            node.text = new
    return changed, etree.tostring(root, encoding="UTF-8") if changed else data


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
