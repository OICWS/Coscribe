"""New looks for single cells, added to the workbook's own style table.

A look starts as the one the cell has in the file, so what a call does not name, such as cell
protection, stays. Existing entries keep their numbers, because every cell refers to them."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from coscribe_xlsx import write_in_schema_order
from coscribe_xlsx.parts import NAMESPACE

from .affected import Unsupported

PART = "xl/styles.xml"
_PARTS = (("font", "fonts", "Font"), ("fill", "fills", "Fill"), ("border", "borders", "Border"))
# The first number a workbook may give a number format of its own.
_OWN_FORMATS = 164


def _key(node: Any) -> tuple[Any, ...]:
    """What the element says, whatever order or spelling its writer chose."""
    attributes = {k: "1" if v == "true" else "0" if v == "false" else v for k, v in node.items()}
    if len(node) == 0 and attributes == {"val": "1"}:
        attributes = {}
    if node.tag == NAMESPACE + "xf":
        # Some programs leave these out where they say what is so anyway.
        attributes = {
            k: v
            for k, v in attributes.items()
            if not (k.startswith("apply") and v == "1")
            and not (k in ("pivotButton", "quotePrefix") and v == "0")
        }
    return node.tag, tuple(sorted(attributes.items())), tuple(sorted(map(_key, node)))


def spreadsheet_element(tag: str, value: Any) -> Any:
    from lxml import etree
    from openpyxl.xml.functions import tostring

    text = tostring(value.to_tree(tag)).decode()
    return etree.fromstring(f'<x xmlns="{NAMESPACE[1:-1]}">{text}</x>')[0]


def style_of(cell: Any) -> Any:
    """A copy of the cell's openpyxl style. A cell without one has the workbook's first."""
    from openpyxl.styles.cell_style import StyleArray

    return StyleArray(cell._style) if cell is not None and cell._style else StyleArray()


class CellStyles:
    def __init__(self, data: bytes) -> None:
        from lxml import etree

        write_in_schema_order()
        self.root = etree.fromstring(data)
        self._looks = self.root.find(NAMESPACE + "cellXfs")
        if self._looks is None:
            raise Unsupported("a workbook without a style table")
        self._known: dict[tuple[Any, ...], int] = {}

    def data(self) -> bytes:
        from lxml import etree

        return bytes(
            etree.tostring(self.root, xml_declaration=True, encoding="UTF-8", standalone=True)
        )

    def look(self, base: int, old: Any, cell: Any) -> int:
        """The number of the look of `cell`, which had the look `base` and the openpyxl style
        `old` in the file."""
        key = base, tuple(style_of(cell)), tuple(old)
        if key not in self._known:
            self._known[key] = self._add(base, old, cell)
        return self._known[key]

    def _add(self, base: int, old: Any, cell: Any) -> int:
        look, new = deepcopy(self._looks[base]), style_of(cell)
        for name, group, flag in _PARTS:
            if getattr(old, name + "Id") != getattr(new, name + "Id"):
                wanted = spreadsheet_element(name, getattr(cell, name))
                number = self._entry(self.root.find(NAMESPACE + group), wanted)
                look.set(name + "Id", str(number))
                look.set("apply" + flag, "1")
        if old.numFmtId != new.numFmtId:
            look.set("numFmtId", str(self._format(cell.number_format)))
            look.set("applyNumberFormat", "1")
        if old.alignmentId != new.alignmentId:
            for node in look.findall(NAMESPACE + "alignment"):
                look.remove(node)
            if len(alignment := spreadsheet_element("alignment", cell.alignment).attrib):
                node = look.makeelement(NAMESPACE + "alignment", dict(alignment))
                look.insert(0, node)
            look.set("applyAlignment", "1")
        return self._entry(self._looks, look)

    @staticmethod
    def _entry(group: Any, node: Any) -> int:
        if group is None:
            raise Unsupported("a workbook without a style table")
        wanted = _key(node)
        for number, known in enumerate(group):
            if _key(known) == wanted:
                return number
        group.append(node)
        group.set("count", str(len(group)))
        return len(group) - 1

    def _format(self, code: str) -> int:
        from lxml import etree
        from openpyxl.styles.numbers import builtin_format_id

        builtin = builtin_format_id(code)
        if builtin is not None:
            return int(builtin)
        group = self.root.find(NAMESPACE + "numFmts")
        if group is None:
            group = etree.Element(NAMESPACE + "numFmts")
            self.root.insert(0, group)
        for node in group:
            if node.get("formatCode") == code:
                return int(node.get("numFmtId"))
        used = [int(node.get("numFmtId")) for node in group]
        number = max([_OWN_FORMATS - 1, *used]) + 1
        etree.SubElement(group, NAMESPACE + "numFmt", numFmtId=str(number), formatCode=code)
        group.set("count", str(len(group)))
        return number
