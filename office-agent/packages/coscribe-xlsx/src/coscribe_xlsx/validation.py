"""Validate the input and candidate Excel XML on private trees, without file contents in errors."""

from __future__ import annotations

from functools import lru_cache
from importlib.resources import files
from threading import Lock
from typing import Any

from .package import EditRefused, Source, xml
from .parts import NAMESPACE as S

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_LOCK = Lock()


@lru_cache
def _schema(name: str) -> Any:
    from lxml import etree

    path = files("coscribe_xlsx_schemas").joinpath("transitional").joinpath(name)
    return etree.XMLSchema(etree.parse(str(path)))


def _fallbacks(root: Any) -> bool:
    # The base schemas understand none of Excel's Choice extensions. Splice
    # the Fallback into the same position so its contents still face the XSD.
    for block in reversed(list(root.iter(_MC + "AlternateContent"))):
        branches = list(block.iterchildren("*"))
        if (block.tail or "").strip():
            return False
        for node in (block, *branches):
            if any(text.strip() for text in node.xpath("text()")):
                return False
            for key in node.attrib:
                if not key.startswith("{") and (node.tag != _MC + "Choice" or key != "Requires"):
                    return False
        fallback = branches.pop() if branches and branches[-1].tag == _MC + "Fallback" else None
        if not branches:
            return False
        for choice in branches:
            requires = choice.get("Requires", "").split()
            if (
                choice.tag != _MC + "Choice"
                or not requires
                or any(prefix not in choice.nsmap for prefix in requires)
            ):
                return False
        if fallback is not None:
            for child in list(fallback):
                block.addprevious(child)
        block.getparent().remove(block)
    return True


def _empty(node: Any) -> bool:
    return (
        next(node.iterchildren("*"), None) is None
        and not any(text.strip() for text in node.itertext())
        and not (node.tail or "").strip()
    )


def _valid(root: Any, schema: str) -> bool:
    from lxml import etree

    # Both schemas require one payload per ext. Check before ignoring any
    # extensions, or an empty or double payload could look like a valid one.
    extensions = [
        ext
        for group in root.iter(S + "extLst", _C + "extLst")
        for ext in group.iterchildren(group.tag.removesuffix("Lst"))
    ]
    if any(len(list(ext.iterchildren("*"))) != 1 for ext in extensions):
        return False
    if not _fallbacks(root):
        return False
    # Excel writes xml:space on preserved strings. The Ecma text type is a simple
    # string, so check the XML attribute here and validate its contents as text.
    for node in root.iter(S + "t"):
        if node.attrib.pop(_SPACE, "default") not in ("default", "preserve"):
            return False
    # MCE permits a reader to ignore extensions outside the base format. The
    # unmodified trees (including all extensions) still go through the exact diff.
    for prefix in root.attrib.pop(_MC + "Ignorable", "").split():
        uri = root.nsmap.get(prefix)
        if not uri or not uri.startswith("http://schemas.microsoft.com/office/"):
            return False
        etree.strip_elements(root, f"{{{uri}}}*", with_tail=False)
        etree.strip_attributes(root, f"{{{uri}}}*")
    emptied = []
    for ext in extensions:
        group = ext.getparent()
        if group is not None and _empty(ext) and set(ext.attrib) <= {"uri"}:
            group.remove(ext)
            if _empty(group) and group.getparent() is not None:
                emptied.append(group)
    with _LOCK:
        xsd = _schema(schema)
        # An empty list is legal. Validate its position before removing it
        # so a misplaced or duplicate extLst cannot disappear from the check.
        if emptied and not xsd.validate(root):
            return False
        for group in emptied:
            group.getparent().remove(group)
        return bool(xsd.validate(root))


def validate(source: Source, *, original: bool) -> None:
    for part, raw in source.entries.items():
        if not part.endswith(".xml") and part not in source.charts:
            continue
        root = xml(raw)
        if part in source.charts:
            valid = root.tag == _C + "chartSpace" and _valid(root, "dml-chart.xsd")
        elif str(root.tag).startswith(S):
            valid = _valid(root, "sml.xsd")
        else:
            continue
        if not valid:
            where = "original Excel file" if original else "edited Excel copy"
            raise EditRefused(f"The {where} has a format error in its workbook or chart XML.")
