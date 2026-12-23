"""Checkboxes on a sheet: Excel's form-control check box, one per cell, each linked to a cell
that holds TRUE or FALSE.

openpyxl reads none of a form control and writes none, so the controls go into the saved file
as parts of their own: a VML drawing (what older readers and LibreOffice draw), one
`ctrlProps` part each (the linked cell) and the sheet's `<controls>` (the anchors Excel uses).
A later save through openpyxl would drop them, so `carry` takes a sheet's controls out of the
file before the save and `put` writes them back after it.
"""

from __future__ import annotations

import re
from copy import copy
from dataclasses import dataclass, field
from itertools import count
from typing import Any

from coscribe_xlsx.parts import rels_path, resolve_part, sheet_parts
from lxml import etree

from .helpers import split_sheet_ref

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
_VML_REL = f"{_REL}/vmlDrawing"
_PROP_REL = f"{_REL}/ctrlProp"
_PROP_TYPE = "application/vnd.ms-excel.controlproperties+xml"
_VML_TYPE = "application/vnd.openxmlformats-officedocument.vmlDrawing"
# The third state is a grey tick: neither on nor off.
_VML_STATES = {"Checked": 1, "Mixed": 2}
_EMU = 9525  # per pixel
_BOX = 16  # the box's side in pixels; Excel draws its own box inside it
# Where `<legacyDrawing>` and `<controls>` go among a worksheet's closing elements.
_AFTER_DRAWING = ("legacyDrawingHF", "drawingHF", "picture", "oleObjects")
_LATER = ("webPublishItems", "tableParts", "extLst")
_BEFORE_DRAWING = (
    "sheetCalcPr", "sheetProtection", "protectedRanges", "scenarios", "autoFilter",
    "sortState", "dataConsolidate", "customSheetViews", "mergeCells", "phoneticPr",
    "conditionalFormatting", "dataValidations", "hyperlinks", "printOptions", "pageMargins",
    "pageSetup", "headerFooter", "rowBreaks", "colBreaks", "customProperties", "cellWatches",
    "ignoredErrors", "smartTags", "drawing",
)  # fmt: skip


@dataclass
class Box:
    """One checkbox: the cell it sits in (0-based column and row) with its offset in pixels, its
    place and size in pixels from the sheet's top left, and the cell it is linked to (`$E$5` or
    `'Help'!$A$2`)."""

    col: int
    row: int
    col_off: int
    row_off: int
    left: float
    top: float
    size: int
    link: str
    # As the file names it: "Checked", "Mixed" for the third state, or "".
    state: str = ""
    name: str = ""


@dataclass
class SheetControls:
    """A sheet's checkboxes, as found in a file or planned by an op."""

    boxes: list[Box] = field(default_factory=list)
    # An edit adds or replaces boxes, so all of them are written anew.
    planned: bool = False


def _pixels_of_column(sheet: Any, index: int) -> float:
    """A column's width in pixels; a `<col>` may cover several columns (`min` to `max`)."""
    width = None
    for dimension in sheet.column_dimensions.values():
        low, high = dimension.min or 0, dimension.max or 0
        if low <= index + 1 <= high and dimension.customWidth and dimension.width:
            width = dimension.width
    if width is None:
        width = sheet.sheet_format.defaultColWidth or 8.43
    return float(width) * 7 + 5


def _pixels_of_row(sheet: Any, index: int) -> float:
    height = sheet.row_dimensions[index + 1].height
    if height is None:
        height = sheet.sheet_format.defaultRowHeight or 15
    return float(height) * 96 / 72


def _link_cells(start: str, count: int, sheet_name: str) -> list[tuple[str, str]]:
    """`count` cells down a column from `start` (`E5` or `Help!E5`), as (sheet, coordinate)."""
    from openpyxl.utils.cell import coordinate_from_string

    name, cell = split_sheet_ref(start, sheet_name)
    column, row = coordinate_from_string(cell.replace("$", ""))
    return [(name, f"{column.upper()}{row + i}") for i in range(count)]


def plan(workbook: Any, op: dict[str, Any]) -> SheetControls:
    """The checkboxes `op` asks for, with each link cell set to FALSE and each cell's text
    indented past its box. Cells are taken row by row, left to right, those with text only."""
    from openpyxl.utils.cell import absolute_coordinate, quote_sheetname, range_boundaries

    sheet = workbook[op["sheet"]]
    bounds = range_boundaries(str(op["range"]).replace("$", ""))
    if any(b is None for b in bounds):
        raise ValueError(f"range {op['range']!r} is not a block of cells such as B5:C68")
    min_col, min_row, max_col, max_row = (int(b or 0) for b in bounds)
    cells = [
        sheet.cell(row=r, column=c)
        for r in range(min_row, max_row + 1)
        for c in range(min_col, max_col + 1)
        if op.get("empty_cells") or str(sheet.cell(row=r, column=c).value or "").strip()
    ]
    if not cells:
        raise ValueError(f"no cell with text in {op['range']}")
    if len(cells) > 1000:
        raise ValueError(f"{len(cells)} checkboxes; at most 1000 on one sheet")
    links = _link_cells(str(op["link"]), len(cells), sheet.title)
    if links[0][0] not in workbook.sheetnames:
        raise ValueError(f"no sheet named {links[0][0]!r} for the link cells")
    labels = {(sheet.title, cell.coordinate) for cell in cells}
    if labels & set(links):
        raise ValueError("the link cells run over the checkboxes' own cells; put them elsewhere")
    controls = SheetControls()
    for link_sheet, link_cell in links:
        workbook[link_sheet][link_cell].value = bool(op.get("checked", False))
    if op.get("list"):
        from . import ticked_list  # openpyxl stays off the startup path

        ticked_list.write(workbook, sheet, cells, links, op)
    for cell, (link_sheet, link_cell) in zip(cells, links, strict=True):
        alignment = copy(cell.alignment)
        if alignment.horizontal in (None, "general"):
            alignment.horizontal = "left"
        alignment.vertical = alignment.vertical or "center"
        alignment.indent = max(int(alignment.indent or 0), 2)
        cell.alignment = alignment
        height = _pixels_of_row(sheet, cell.row - 1)
        size = int(max(8, min(_BOX, height - 2)))
        row_off = int(max(0.0, (height - size) / 2))
        prefix = "" if link_sheet == sheet.title else f"{quote_sheetname(link_sheet)}!"
        controls.boxes.append(
            Box(
                col=cell.column - 1,
                row=cell.row - 1,
                col_off=3,
                row_off=row_off,
                left=sum(_pixels_of_column(sheet, i) for i in range(cell.column - 1)) + 3,
                top=sum(_pixels_of_row(sheet, i) for i in range(cell.row - 1)) + row_off,
                size=size,
                link=prefix + absolute_coordinate(link_cell),
                state="Checked" if op.get("checked", False) else "",
            )
        )
    return controls


# ---- reading a file's checkboxes ------------------------------------------------------------


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def _vml_shapes(vml: bytes) -> dict[str, tuple[float, float, str]]:
    """Each VML shape's place in pixels (from its `margin-left/top` in pt) and its caption, by
    its spid number."""
    shapes = {}
    for shape in re.finditer(
        r"<v:shape\b([^>]*)>(.*?)</v:shape>", vml.decode("utf-8", "ignore"), re.S
    ):
        tag, body = shape.groups()
        sid = re.search(r'\bid="_x0000_s(\d+)"', tag)
        left = re.search(r"margin-left:\s*([\d.]+)pt", tag)
        top = re.search(r"margin-top:\s*([\d.]+)pt", tag)
        textbox = re.search(r"<v:textbox\b.*?</v:textbox>", body, re.S)
        caption = re.sub(r"<[^>]+>", "", textbox.group(0)).strip() if textbox else ""
        if sid:
            shapes[sid.group(1)] = (
                float(left.group(1)) * 4 / 3 if left else 0.0,
                float(top.group(1)) * 4 / 3 if top else 0.0,
                caption,
            )
    return shapes


def _number(at: Any, tag: str) -> int:
    return int(float(at.findtext(_q(_XDR, tag)) or 0))


def _sheet_boxes(entries: dict[str, bytes], part: str) -> list[Box] | None:
    """The sheet's checkboxes, or None where a control on it is one this module would not write
    back as it was: another kind, a caption, a missing link."""
    rels_part = rels_path(part)
    if rels_part not in entries:
        return None
    rels = {
        rel.get("Id"): (rel.get("Type"), resolve_part(part, rel.get("Target", "")))
        for rel in etree.fromstring(entries[rels_part]).iter(_q(_PKG, "Relationship"))
    }
    root = etree.fromstring(entries[part])
    shapes: dict[str, tuple[float, float, str]] = {}
    for drawing in root.iter(_q(_MAIN, "legacyDrawing")):
        kind, target = rels.get(drawing.get(_q(_REL, "id")), ("", ""))
        if kind == _VML_REL and target in entries:
            shapes.update(_vml_shapes(entries[target]))
    boxes = []
    for control in root.iter(_q(_MAIN, "control")):
        kind, target = rels.get(control.get(_q(_REL, "id")), ("", ""))
        if kind != _PROP_REL or target not in entries:
            return None
        prop = etree.fromstring(entries[target])
        anchor = control.find(f".//{_q(_MAIN, 'from')}")
        to = control.find(f".//{_q(_MAIN, 'to')}")
        left, top, caption = shapes.get(control.get("shapeId", ""), (0.0, 0.0, ""))
        if (
            (prop.get("objectType") or "CheckBox").lower() != "checkbox"
            or anchor is None
            or to is None
            or not prop.get("fmlaLink")
            or caption
        ):
            return None
        same_row = _number(to, "row") == _number(anchor, "row")
        boxes.append(
            Box(
                col=_number(anchor, "col"),
                row=_number(anchor, "row"),
                col_off=_number(anchor, "colOff") // _EMU,
                row_off=_number(anchor, "rowOff") // _EMU,
                left=left,
                top=top,
                size=max(8, (_number(to, "rowOff") - _number(anchor, "rowOff")) // _EMU)
                if same_row
                else _BOX,
                link=prop.get("fmlaLink", ""),
                state=prop.get("checked", "") if prop.get("checked") in _VML_STATES else "",
                name=control.get("name", ""),
            )
        )
    return boxes


def carry(entries: dict[str, bytes]) -> tuple[dict[str, SheetControls], list[str]]:
    """Each sheet's checkboxes by sheet name, and the sheets whose form controls cannot be
    written back as they were (those are left to the guard, which keeps the user's file)."""
    found: dict[str, SheetControls] = {}
    refused: list[str] = []
    for name, part in sheet_parts(entries).items():
        if part not in entries or b"<controls" not in entries[part]:
            continue
        boxes = _sheet_boxes(entries, part)
        if boxes is None:
            refused.append(name)
        elif boxes:
            found[name] = SheetControls(boxes)
    return found, refused


# ---- writing them ---------------------------------------------------------------------------


def _vml(boxes: list[Box], block: int) -> bytes:
    shapes = []
    for i, box in enumerate(boxes):
        sid = block * 1024 + 1 + i
        anchor = ", ".join(
            str(v)
            for v in (
                box.col, box.col_off, box.row, box.row_off,
                box.col, box.col_off + box.size, box.row, box.row_off + box.size,
            )
        )  # fmt: skip
        style = (
            f"position:absolute;margin-left:{box.left * 0.75:.2f}pt;"
            f"margin-top:{box.top * 0.75:.2f}pt;width:{box.size * 0.75:.2f}pt;"
            f"height:{box.size * 0.75:.2f}pt;z-index:{i + 1}"
        )
        ticked = _VML_STATES.get(box.state)
        checked = f"<x:Checked>{ticked}</x:Checked>" if ticked else ""
        shapes.append(
            f'<v:shape id="_x0000_s{sid}" type="#_x0000_t201" style="{style}" filled="f" '
            'fillcolor="window [65]" stroked="f" strokecolor="windowText [64]" o:insetmode="auto">'
            '<v:path shadowok="t" strokeok="t" fillok="t"/><o:lock v:ext="edit" rotation="t"/>'
            '<v:textbox style="mso-direction-alt:auto" o:singleclick="f"><div style="text-align:'
            'left"></div></v:textbox><x:ClientData ObjectType="Checkbox">'
            f"<x:Anchor>{anchor}</x:Anchor><x:AutoFill>False</x:AutoFill><x:AutoLine>False"
            "</x:AutoLine><x:TextVAlign>Center</x:TextVAlign>"
            f"<x:FmlaLink>{_escape(box.link)}</x:FmlaLink>{checked}<x:NoThreeD/></x:ClientData>"
            "</v:shape>"
        )
    return (
        '<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:'
        'office" xmlns:x="urn:schemas-microsoft-com:office:excel"><o:shapelayout v:ext="edit">'
        f'<o:idmap v:ext="edit" data="{block}"/></o:shapelayout><v:shapetype id="_x0000_t201" '
        'coordsize="21600,21600" o:spt="201" path="m,l,21600r21600,l21600,xe"><v:stroke '
        'joinstyle="miter"/><v:path shadowok="f" o:extrusionok="f" strokeok="f" fillok="f" '
        'o:connecttype="rect"/><o:lock v:ext="edit" shapetype="t"/></v:shapetype>'
        + "".join(shapes)
        + "</xml>"
    ).encode("utf-8")


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def _prop(box: Box) -> bytes:
    checked = f' checked="{box.state}"' if box.state else ""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<formControlPr xmlns="{_X14}" objectType="CheckBox"{checked} '
        f'fmlaLink="{_escape(box.link)}" lockText="1" noThreeD="1"/>'
    ).encode()


def _place(root: Any, element: Any, after: tuple[str, ...], before: tuple[str, ...]) -> None:
    """Insert `element` after the last child named in `after`, else before the first in `before`,
    else at the end, which is where the worksheet schema orders it."""
    children = list(root)
    names = [etree.QName(child).localname for child in children]
    last = max((i for i, n in enumerate(names) if n in after), default=None)
    if last is not None:
        children[last].addnext(element)
        return
    first = min((i for i, n in enumerate(names) if n in before), default=None)
    if first is not None:
        children[first].addprevious(element)
    else:
        root.append(element)


def place_drawing(root: Any, element: Any) -> None:
    _place(root, element, _BEFORE_DRAWING, (*_AFTER_DRAWING, "controls", *_LATER))


def place_controls(root: Any, element: Any) -> None:
    _place(root, element, (*_BEFORE_DRAWING, "legacyDrawing", *_AFTER_DRAWING), _LATER)


def _next_number(entries: dict[str, bytes], prefix: str, suffix: str) -> int:
    used = [
        int(m.group(1))
        for name in entries
        if (m := re.fullmatch(re.escape(prefix) + r"(\d+)" + re.escape(suffix), name))
    ]
    return max(used, default=0) + 1


def _names(boxes: list[Box]) -> list[str]:
    """Each box's own name, and for a new one the first that no other box on the sheet has."""
    taken = {box.name.casefold() for box in boxes}
    free = (name for n in count(1) if (name := f"Check Box {n}").casefold() not in taken)
    return [box.name or next(free) for box in boxes]


def put(entries: dict[str, bytes], sheet: str, controls: SheetControls) -> None:
    """Write `controls` into the package `entries` for `sheet`, which must have no VML drawing
    (openpyxl writes one only for comments)."""
    part = sheet_parts(entries)[sheet]
    root = etree.fromstring(entries[part])
    if root.find(_q(_MAIN, "legacyDrawing")) is not None:
        raise ValueError(f"sheet {sheet!r} has comments; checkboxes cannot be added beside them")
    rels_part = rels_path(part)
    rels = (
        etree.fromstring(entries[rels_part])
        if rels_part in entries
        else etree.Element(_q(_PKG, "Relationships"), nsmap={None: _PKG})
    )
    taken = {rel.get("Id") for rel in rels}

    def relate(kind: str, target_part: str) -> str:
        number = 1
        while f"rId{number}" in taken:
            number += 1
        rid = f"rId{number}"
        taken.add(rid)
        etree.SubElement(
            rels,
            _q(_PKG, "Relationship"),
            Id=rid,
            Type=kind,
            Target="../" + target_part.removeprefix("xl/"),
        )
        return rid

    block = _next_number(entries, "xl/drawings/vmlDrawing", ".vml")
    vml_part = f"xl/drawings/vmlDrawing{block}.vml"
    entries[vml_part] = _vml(controls.boxes, block)
    legacy = etree.Element(_q(_MAIN, "legacyDrawing"))
    legacy.set(_q(_REL, "id"), relate(_VML_REL, vml_part))
    place_drawing(root, legacy)

    outer = etree.Element(_q(_MC, "AlternateContent"), nsmap={"mc": _MC, "x14": _X14, "xdr": _XDR})
    holder = etree.SubElement(etree.SubElement(outer, _q(_MC, "Choice"), Requires="x14"),
                              _q(_MAIN, "controls"))  # fmt: skip
    first = _next_number(entries, "xl/ctrlProps/ctrlProp", ".xml")
    names = _names(controls.boxes)
    for i, box in enumerate(controls.boxes):
        prop_part = f"xl/ctrlProps/ctrlProp{first + i}.xml"
        entries[prop_part] = _prop(box)
        inner = etree.SubElement(holder, _q(_MC, "AlternateContent"))
        control = etree.SubElement(
            etree.SubElement(inner, _q(_MC, "Choice"), Requires="x14"),
            _q(_MAIN, "control"),
            shapeId=str(block * 1024 + 1 + i),
            name=names[i],
        )
        control.set(_q(_REL, "id"), relate(_PROP_REL, prop_part))
        pr = etree.SubElement(control, _q(_MAIN, "controlPr"), defaultSize="0", autoFill="0",
                              autoLine="0", autoPict="0")  # fmt: skip
        anchor = etree.SubElement(pr, _q(_MAIN, "anchor"), moveWithCells="1")
        for tag, col_off, row_off in (
            ("from", box.col_off, box.row_off),
            ("to", box.col_off + box.size, box.row_off + box.size),
        ):
            at = etree.SubElement(anchor, _q(_MAIN, tag))
            for name, value in (("col", box.col), ("colOff", col_off * _EMU),
                                ("row", box.row), ("rowOff", row_off * _EMU)):  # fmt: skip
                etree.SubElement(at, _q(_XDR, name)).text = str(value)
    place_controls(root, outer)

    entries[part] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    entries[rels_part] = etree.tostring(
        rels, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    _declare_types(entries, [f"/{name}" for name in entries if name.startswith("xl/ctrlProps/")])


def _declare_types(entries: dict[str, bytes], props: list[str]) -> None:
    types = etree.fromstring(entries["[Content_Types].xml"])
    defaults = {d.get("Extension") for d in types.iter(_q(_CT, "Default"))}
    if "vml" not in defaults:
        types.insert(0, etree.Element(_q(_CT, "Default"), Extension="vml", ContentType=_VML_TYPE))
    overrides = {o.get("PartName") for o in types.iter(_q(_CT, "Override"))}
    for name in props:
        if name not in overrides:
            etree.SubElement(types, _q(_CT, "Override"), PartName=name, ContentType=_PROP_TYPE)
    entries["[Content_Types].xml"] = etree.tostring(
        types, xml_declaration=True, encoding="UTF-8", standalone=True
    )
