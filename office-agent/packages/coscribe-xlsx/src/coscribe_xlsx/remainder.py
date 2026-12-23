"""What the typed fields leave out: every other setting, object and part of the package.

The comparison is closed by default. Whatever `compare.py` does not read as a field of its own
lands here under the name the file gives it, so a change nobody modelled is reported rather than
called clean. Only differences in how a program writes the same content are removed: attributes
that repeat a schema default, empty containers, revision marks and values Excel derives again.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import cache
from hashlib import sha256
from typing import Any

from .parts import NAMESPACE, REL_ID, rels_path, resolve_part

Remainder = dict[tuple[str, str, str], Any]

# The kinds of key found here, for a caller that treats a typed field differently.
KINDS = frozenset(
    {
        "active sheet",
        "chart frame",
        "chart part",
        "cell metadata",
        "document property",
        "extension",
        "link text",
        "object",
        "part",
        "pivot layout",
        "related",
        "rich text",
        "setting",
        "sheet order",
        "table format",
    }
)

_OFF = {"0", "false"}
# Omitting one of these means the same as writing it (ECMA-376 part 1, section 18).
_DEFAULTS: dict[str, dict[str, str]] = {
    "sheetPr": {"filterMode": "0", "published": "1", "enableFormatConditionsCalculation": "1"}
    | dict.fromkeys(("syncHorizontal", "syncVertical", "transitionEvaluation"), "0")
    | {"transitionEntry": "0"},
    "outlinePr": {
        "applyStyles": "0",
        "summaryBelow": "1",
        "summaryRight": "1",
        "showOutlineSymbols": "1",
    },
    "pageSetUpPr": {"autoPageBreaks": "1", "fitToPage": "0"},
    "sheetView": dict.fromkeys(
        ("windowProtection", "showFormulas", "rightToLeft", "tabSelected"), "0"
    )
    | dict.fromkeys(
        (
            "showGridLines",
            "showRowColHeaders",
            "showZeros",
            "showRuler",
            "showOutlineSymbols",
            "defaultGridColor",
            "showWhiteSpace",
        ),
        "1",
    )
    | {
        "view": "normal",
        "colorId": "64",
        "workbookViewId": "0",
        "zoomScale": "100",
        "zoomScaleNormal": "0",
        "zoomScaleSheetLayoutView": "0",
        "zoomScalePageLayoutView": "0",
        "topLeftCell": "A1",
    },
    "pane": {"xSplit": "0", "ySplit": "0", "topLeftCell": "A1", "activePane": "topLeft"}
    | {"state": "split"},
    "selection": {"pane": "topLeft", "activeCell": "A1", "activeCellId": "0", "sqref": "A1"},
    "sheetProtection": dict.fromkeys(
        ("sheet", "objects", "scenarios", "selectLockedCells", "selectUnlockedCells"), "0"
    )
    | dict.fromkeys(
        (
            "formatCells",
            "formatColumns",
            "formatRows",
            "insertColumns",
            "insertRows",
            "insertHyperlinks",
            "deleteColumns",
            "deleteRows",
            "sort",
            "autoFilter",
            "pivotTables",
        ),
        "1",
    ),
    "printOptions": dict.fromkeys(
        ("horizontalCentered", "verticalCentered", "headings", "gridLines"), "0"
    )
    | {"gridLinesSet": "1"},
    "headerFooter": {"differentOddEven": "0", "differentFirst": "0"}
    | {"scaleWithDoc": "1", "alignWithMargins": "1"},
    "brk": {"id": "0", "min": "0", "max": "0", "man": "0", "pt": "0"},
    "dataValidations": {"disablePrompts": "0"},
    "workbookPr": dict.fromkeys(
        (
            "date1904",
            "filterPrivacy",
            "promptedSolutions",
            "backupFile",
            "hidePivotFieldList",
            "showPivotChartFilter",
            "allowRefreshQuery",
            "publishItems",
            "checkCompatibility",
            "refreshAllConnections",
        ),
        "0",
    )
    | dict.fromkeys(
        (
            "showBorderUnselectedTables",
            "showInkAnnotation",
            "saveExternalLinkValues",
            "autoCompressPictures",
        ),
        "1",
    )
    | {"showObjects": "all", "updateLinks": "userSet"},
    "workbookProtection": dict.fromkeys(("lockStructure", "lockWindows", "lockRevision"), "0"),
    "workbookView": {"visibility": "visible", "minimized": "0", "tabRatio": "600"}
    | {"firstSheet": "0", "activeTab": "0"}
    | dict.fromkeys(
        (
            "showHorizontalScroll",
            "showVerticalScroll",
            "showSheetTabs",
            "autoFilterDateGrouping",
        ),
        "1",
    ),
    "calcPr": {"calcMode": "auto", "refMode": "A1", "iterate": "0", "iterateCount": "100"}
    | {"iterateDelta": "0.001", "forceFullCalc": "0"}
    | dict.fromkeys(("fullPrecision", "calcCompleted", "calcOnSave", "concurrentCalc"), "1"),
    # A new workbook names these two. Leaving them out keeps the same gallery entries.
    "tableStyles": {
        "defaultTableStyle": "TableStyleMedium9",
        "defaultPivotStyle": "PivotStyleLight16",
    },
    "phoneticPr": {"fontId": "1", "type": "fullwidthKatakana", "alignment": "left"},
}
# A program's own bookkeeping. None of it is content, and each save writes it again.
_BOOKKEEPING = {"count", "uniqueCount", "manualBreakCount", "calcId", "fullCalcOnLoad"} | {
    "defaultThemeVersion"
}
# Attributes that hold a person's words, where `true` is not another way to write `1`.
_WORDS = frozenset(
    "altText caption codeName colHeaderCaption comment customMenu dataCaption descr description "
    "display displayFolder displayName error errorCaption errorTitle grandTotalCaption help "
    "location memberName missingCaption name prompt promptTitle propertyName rowHeaderCaption "
    "statusBar stringValue1 stringValue2 subtotalCaption tag text title tooltip totalsRowLabel "
    "uniqueName userName value".split()
)
_WORDS_IN_VAL = {"filter", "customFilter"}
_BOOKKEEPING_EXTENSIONS = {
    "http://schemas.microsoft.com/office/mac/excel/2008/main",
    "{140A7094-0E35-4892-8432-C4D2E57EDEB5}",  # the reference base of chart tracking
    "{B58B0392-4F1F-4190-BB64-5DF3571DCE5F}",  # the calculation features Excel itself has
}
_REVISION_MARKS = tuple(
    f"{{{uri}}}"
    for uri in (
        "http://schemas.microsoft.com/office/spreadsheetml/2014/revision",
        "http://schemas.microsoft.com/office/spreadsheetml/2015/revision2",
        "http://schemas.microsoft.com/office/spreadsheetml/2016/revision3",
        "http://schemas.microsoft.com/office/spreadsheetml/2016/revision6",
        "http://schemas.microsoft.com/office/spreadsheetml/2016/revision9",
        "http://schemas.microsoft.com/office/spreadsheetml/2016/revision10",
        "http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac",
        "http://schemas.openxmlformats.org/markup-compatibility/2006",
    )
)
# Containers and settings that say nothing once empty. In other elements, such as a drawing's
# `noFill`, being there is the content.
_EMPTY = {
    *("sheetPr", "outlinePr", "pageSetUpPr", "sheetViews", "sheetView", "pane", "selection"),
    *("printOptions", "headerFooter", "oddHeader", "oddFooter", "evenHeader", "evenFooter"),
    *("firstHeader", "firstFooter", "rowBreaks", "colBreaks", "hyperlinks", "dataValidations"),
    *("workbookPr", "bookViews", "workbookView", "calcPr", "extLst", "tableStyles"),
    *("colors", "indexedColors", "mruColors", "customSheetViews", "pageSetup"),
}

# Worksheet children that `compare.py` reads in full.
_SHEET_FIELDS = {
    "dimension",
    "cellWatches",
    "ignoredErrors",
    "sheetFormatPr",
    "cols",
    "sheetData",
    "autoFilter",
    "mergeCells",
    "conditionalFormatting",
    "tableParts",
    "pageMargins",
}
_X14_RULES = "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}conditionalFormattings"
_WORKBOOK_FIELDS = {"fileVersion", "sheets", "definedNames", "pivotCaches", "bookViews"} | {
    "revisionPtr"
}
# Relationships whose target `compare.py` follows itself.
_FOLLOWED = {"table", "chart", "pivotTable", "pivotCacheDefinition", "worksheet", "sharedStrings"}
# Rebuilt from the cells, or named by the relationships and types around them.
_DERIVED_PARTS = {"xl/calcChain.xml", "xl/sharedStrings.xml", "[Content_Types].xml"}
_APP_HOST = {"Application", "AppVersion", "TitlesOfParts", "HeadingPairs", "TotalTime"} | {
    "LinksUpToDate",
    "SharedDoc",
    "HyperlinksChanged",
    "ScaleCrop",
    "DocSecurity",
}


@cache
def _pivot_defaults() -> dict[str, dict[str, str]]:
    from inspect import signature

    from openpyxl.pivot import table

    kinds = ("TableDefinition", "PivotField", "FieldItem", "DataField", "RowColItem", "PivotArea")
    found: dict[str, dict[str, str]] = {}
    for kind in (getattr(table, name) for name in kinds):
        parameters = signature(kind.__init__).parameters.values()
        found[kind.tagname] = {
            p.name: str(int(p.default)) if isinstance(p.default, bool) else str(p.default)
            for p in parameters
            if isinstance(p.default, bool | int | str)
        }
    return found


def _local(name: str) -> str:
    return name.rpartition("}")[2]


def canonical(node: Any, links: dict[str, Any] | None = None) -> tuple[Any, ...] | None:
    """An element without its writer's choices. None says it is the same as an absent one."""
    tag = node.tag.removeprefix(NAMESPACE)
    main = tag != node.tag
    defaults = (_DEFAULTS.get(tag) or _pivot_defaults().get(tag, {})) if main else {}
    attributes = {}
    for name, value in node.attrib.items():
        if (main and name in _BOOKKEEPING) or name.startswith(_REVISION_MARKS):
            continue
        if links and name.startswith(REL_ID[:-2]):
            value = links.get(value, value)
        elif value in ("true", "false") and not (
            name in _WORDS or (name == "val" and tag in _WORDS_IN_VAL)
        ):
            value = "1" if value == "true" else "0"
        if defaults.get(name) != value:
            attributes[name] = value
    children = tuple(
        child
        for item in node
        if isinstance(item.tag, str) and (child := canonical(item, links)) is not None
    )
    text = None if children or not (node.text or "").strip() else node.text
    if not attributes and not children and text is None and tag in _EMPTY:
        return None
    return node.tag, attributes, text, children


class Package:
    """Parts by content, whatever number a program gave the file."""

    def __init__(self, archive: Any) -> None:
        self.archive = archive
        self.names = set(archive.namelist())
        self.seen: set[str] = set()
        self._active: set[str] = set()

    def xml(self, part: str) -> Any:
        from lxml import etree

        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        return etree.fromstring(self.archive.read(part), parser)

    def relations(self, part: str) -> Iterator[tuple[str, str, str, bool]]:
        rels = rels_path(part).lstrip("/")
        if rels not in self.names:
            return
        self.seen.add(rels)
        for rel in self.xml(rels):
            external = rel.get("TargetMode") == "External"
            target = rel.get("Target", "")
            yield (
                rel.get("Id", ""),
                rel.get("Type", "").rpartition("/")[2],
                target if external else resolve_part(part, target).lstrip("/"),
                external,
            )

    def content(self, part: str) -> Any:
        """The part and everything it links to. Relationship IDs are replaced by their targets."""
        self.seen.add(part)
        if part not in self.names or part in self._active:
            return part
        self._active.add(part)
        links = {
            rid: (kind, target if external else self.content(target))
            for rid, kind, target, external in self.relations(part)
        }
        self._active.discard(part)
        if part.endswith((".xml", ".vml", ".rels")):
            from lxml import etree

            try:
                # A link the XML never names still ties a part to this one.
                return canonical(self.xml(part), links), sorted(map(repr, links.values()))
            except etree.XMLSyntaxError:
                pass
        return sha256(self.archive.read(part)).hexdigest(), sorted(map(repr, links.values()))


def _put(fields: Remainder, sheet: str, kind: str, address: str, value: Any) -> None:
    # Several elements of one name, such as two extensions, share a key in their file order.
    if value is not None:
        fields.setdefault((sheet, kind, address), []).append(value)


def _views(root: Any, sheet: str, fields: Remainder) -> None:
    for view in root.iterfind(f"{NAMESPACE}sheetViews/{NAMESPACE}sheetView"):
        view.attrib.pop("rightToLeft", None)
        for tag, name in (("pane", "panes"), ("selection", "selection")):
            for node in view.findall(NAMESPACE + tag):
                _put(fields, sheet, "setting", name, canonical(node))
                view.remove(node)


def _objects(package: Package, drawing: str, sheet: str, fields: Remainder) -> None:
    """Pictures, shapes and controls. `compare.py` reads the anchors that hold a chart."""
    from openpyxl.utils import get_column_letter

    package.seen.add(drawing)
    links: dict[str, Any] = {}
    charts: dict[str, list[Any]] = {}
    for rid, kind, target, external in package.relations(drawing):
        if kind in _FOLLOWED:
            package.seen.add(target)
            # Its style, colors and the shapes drawn on it. Their file numbers can change.
            charts[rid] = [
                (kin, part if outside else package.content(part))
                for _, kin, part, outside in package.relations(target)
            ]
        else:
            links[rid] = (kind, target if external else package.content(target))
    for anchor in package.xml(drawing):
        if not isinstance(anchor.tag, str):
            continue
        column = int(anchor.findtext("{*}from/{*}col", "0")) + 1
        row = int(anchor.findtext("{*}from/{*}row", "0")) + 1
        at = f"{get_column_letter(column)}{row}"
        chart = anchor.find(".//{*}chart")
        if chart is None:
            _put(fields, sheet, "object", at, canonical(anchor, links))
            continue
        _put(fields, sheet, "chart part", at, charts.get(chart.get(REL_ID, "")) or None)
        frame = anchor.find("{*}graphicFrame")
        about = anchor.find(".//{*}cNvPr")
        said = [
            {k: v for k, v in node.attrib.items() if k != "id" and v}
            for node in (frame, about, anchor.find("{*}clientData"))
            if node is not None
        ]
        _put(fields, sheet, "chart frame", at, [part for part in said if part] or None)


def _cells(root: Any, sheet: str, rich: dict[str, Any], fields: Remainder) -> None:
    # A large sheet has few of these cells, and XPath finds them without a Python step for each.
    wanted = "@cm or @vm or @ph or m:is/m:r or m:is/m:rPh" + (" or @t='s'" if rich else "")
    names = {"m": NAMESPACE[1:-1]}
    for cell in root.xpath(f"m:sheetData/m:row/m:c[{wanted}]", namespaces=names):
        address = cell.get("r", "")
        text = None
        if cell.get("t") == "s":
            text = rich.get(cell.findtext(NAMESPACE + "v", ""))
        elif cell.get("t") == "inlineStr":
            text = _runs(cell.find(NAMESPACE + "is"))
        _put(fields, sheet, "rich text", address, text)
        # Dynamic arrays and linked data types hang off these two indexes.
        extra = {name: cell.get(name) for name in ("cm", "vm", "ph") if cell.get(name)}
        _put(fields, sheet, "cell metadata", address, extra or None)


def _table(table: Any, sheet: str, fields: Remainder) -> None:
    """Styles, calculated columns and totals. The range, headers and filter are typed."""
    name = table.get("displayName", "")
    for key in ("id", "name", "ref", "headerRowCount", "totalsRowCount", "totalsRowShown"):
        table.attrib.pop(key, None)
    for node in table.findall(NAMESPACE + "autoFilter"):
        table.remove(node)
    for column in table.iterfind(f"{NAMESPACE}tableColumns/{NAMESPACE}tableColumn"):
        column.attrib.pop("id", None)
    _put(fields, sheet, "table format", name, canonical(table))


def _pivot(report: Any, sheet: str, fields: Remainder) -> None:
    """Fields, totals and style. The members shown are typed, and Excel lays out the rows."""
    for name in ("cacheId", REL_ID):
        report.attrib.pop(name, None)
    for name in ("fieldListSortAscending", "mdxSubqueries"):
        if report.get(name) in _OFF:
            del report.attrib[name]
    for tag in ("rowItems", "colItems"):
        for node in report.findall(NAMESPACE + tag):
            report.remove(node)
    for node in report.iterfind(f"{NAMESPACE}pivotFields/{NAMESPACE}pivotField"):
        for items in node.findall(NAMESPACE + "items"):
            node.remove(items)
    for page in report.iterfind(f"{NAMESPACE}pageFields/{NAMESPACE}pageField"):
        page.attrib.pop("item", None)
    _put(fields, sheet, "pivot layout", report.get("name", ""), canonical(report))


def _runs(item: Any) -> Any:
    # A run without properties looks like the rest of the cell, so it says nothing of its own.
    if item is None or all(item.find(path) is None for path in ("{*}r/{*}rPr", "{*}rPh")):
        return None
    # The same runs stand in <si> when a cell shares them and in <is> when it holds them.
    return [canonical(node) for node in item if isinstance(node.tag, str)]


def _extensions(node: Any, sheet: str, links: dict[str, Any], fields: Remainder) -> None:
    for extension in node:
        uri = extension.get("uri", "")
        if extension.find(_X14_RULES) is None and uri not in _BOOKKEEPING_EXTENSIONS:
            _put(fields, sheet, "extension", uri, canonical(extension, links))


def _sheet(
    package: Package, part: str, sheet: str, rich: dict[str, Any], fields: Remainder
) -> None:
    root = package.xml(part)
    package.seen.add(part)
    links: dict[str, Any] = {}
    # Cells hold no relationship IDs, and there can be very many of them.
    named = {
        value
        for top in root
        if top.tag != NAMESPACE + "sheetData"
        for node in top.iter()
        for key, value in node.attrib.items()
        if key == REL_ID
    }
    for rid, kind, target, external in package.relations(part):
        if kind in ("drawing", "table") and rid not in named:
            # Its part is still in the file, but Excel no longer shows it.
            _put(fields, sheet, "related", kind, "not shown")
        if kind == "drawing" and not external:
            _objects(package, target, sheet, fields)
        elif kind == "table" and target in package.names:
            package.seen.add(target)
            _table(package.xml(target), sheet, fields)
        elif kind == "pivotTable" and target in package.names:
            package.seen.add(target)
            _pivot(package.xml(target), sheet, fields)
        elif kind == "hyperlink" or kind in _FOLLOWED:
            package.seen.add(target)
        else:
            links[rid] = (kind, target if external else package.content(target))
            if rid not in named:
                _put(fields, sheet, "related", kind, links[rid])
    _cells(root, sheet, rich, fields)
    _views(root, sheet, fields)
    for node in root:
        if not isinstance(node.tag, str) or (tag := _local(node.tag)) in _SHEET_FIELDS:
            continue
        if tag == "sheetPr":
            for color in node.findall(NAMESPACE + "tabColor"):
                node.remove(color)
        elif tag == "pageSetup":
            printer = node.get(REL_ID)
            node.attrib.clear()
            if printer:
                node.set(REL_ID, printer)
        elif tag == "drawing":
            continue
        elif tag == "hyperlinks":
            for link in node:
                said = {key: link.get(key) for key in ("tooltip", "display") if link.get(key)}
                _put(fields, sheet, "link text", link.get("ref", ""), said or None)
            continue
        elif tag == "dataValidations":
            for rule in list(node):
                node.remove(rule)
        elif tag == "extLst":
            _extensions(node, sheet, links, fields)
            continue
        elif tag == "phoneticPr" and node.get("type") == "noConversion":
            continue
        _put(fields, sheet, "setting", tag, canonical(node, links))


def _workbook(package: Package, main: str, order: list[str], fields: Remainder) -> None:
    root = package.xml(main)
    package.seen.add(main)
    links: dict[str, Any] = {}
    for rid, kind, target, external in package.relations(main):
        if kind in _FOLLOWED or kind in ("styles", "calcChain"):
            package.seen.add(target)
            continue
        links[rid] = (kind, target if external else package.content(target))
        _put(fields, "", "related", kind, links[rid])
    fields["", "sheet order", ""] = tuple(order)
    for view in root.iterfind(f"{NAMESPACE}bookViews/{NAMESPACE}workbookView"):
        active = int(view.attrib.pop("activeTab", "0"))
        _put(fields, "", "active sheet", "", order[active] if active < len(order) else active)
        _put(fields, "", "setting", "workbookView", canonical(view))
    for node in root:
        if not isinstance(node.tag, str) or (tag := _local(node.tag)) in _WORKBOOK_FIELDS:
            continue
        # The folder the file was last saved in.
        if tag == "AlternateContent" and node.find(".//{*}absPath") is not None:
            continue
        if tag == "extLst":
            _extensions(node, "", links, fields)
        else:
            _put(fields, "", "setting", tag, canonical(node, links))


def _styles(package: Package, part: str, fields: Remainder) -> None:
    if part not in package.names:
        return
    root = package.xml(part)
    for tag in ("tableStyles", "colors", "extLst"):
        for node in root.findall(NAMESPACE + tag):
            if not _built_in(node):
                _put(fields, "", "setting", tag, canonical(node))


def _built_in(node: Any) -> bool:
    """The palette and slicer styles that a workbook has without saying so."""
    from openpyxl.styles.colors import COLOR_INDEX

    if _local(node.tag) == "colors":
        # mruColors is the list of colours last picked in the program.
        palette = [color.get("rgb") for color in node.iterfind("{*}indexedColors/{*}rgbColor")]
        return tuple(palette) == COLOR_INDEX[: len(palette)]
    return _local(node.tag) == "extLst" and not any(len(item) for ext in node for item in ext)


def _properties(package: Package, fields: Remainder) -> None:
    for _, kind, target, external in package.relations(""):
        if kind == "officeDocument" or external or target not in package.names:
            continue
        if kind not in ("core-properties", "extended-properties"):
            _put(fields, "", "related", kind, package.content(target))
            continue
        package.seen.add(target)
        for node in package.xml(target):
            name = _local(node.tag)
            if name == "modified" or (kind == "extended-properties" and name in _APP_HOST):
                continue
            text = (node.text or "").strip()
            # A program can drop or add fractions of a second to the same moment.
            text = text[:19] if name == "created" else text
            _put(fields, "", "document property", name, text or None)


def remainder(archive: Any, sheets: dict[str, str]) -> Remainder:
    """Every setting, object and part that has no typed field, keyed like one."""
    package = Package(archive)
    fields: Remainder = {}
    main = next((t for _, k, t, _ in package.relations("") if k == "officeDocument"), "")
    main = main or "xl/workbook.xml"
    rich: dict[str, Any] = {}
    styles = "xl/styles.xml"
    for _, kind, target, _ in package.relations(main):
        if kind == "sharedStrings" and target in package.names:
            for index, item in enumerate(package.xml(target)):
                if (runs := _runs(item)) is not None:
                    rich[str(index)] = runs
        elif kind == "styles":
            styles = target
    for sheet, part in sheets.items():
        _sheet(package, part, sheet, rich, fields)
    _workbook(package, main, list(sheets), fields)
    _styles(package, styles, fields)
    _properties(package, fields)
    # Nothing links to these, so no field above can have looked at them.
    for part in sorted(package.names - package.seen - _DERIVED_PARTS):
        # The rows a pivot table keeps are typed, wherever their part ends up.
        if not part.endswith("/") and not part.startswith(("xl/pivotCache/", "xl/pivotTables/_")):
            _put(fields, "", "part", re.sub(r"\d+(?=\.\w+$)", "", part), package.content(part))
    return fields
