"""Sheet-qualified and legacy drawing references used in workbook patches."""

from __future__ import annotations

import re
from html import unescape
from typing import Any

_VML_FORMULA = re.compile(r"(<(?:[^\s<>/:!?]+:)?Fmla(?!Macro)\w+(?:\s[^>]*)?>)([^<]*)(?=<)")


def split_sheet_ref(ref: str, default_sheet: str) -> tuple[str, str]:
    """`'Sales data'!A1:C13` or `A1:C13` -> (sheet, range)."""
    if "!" not in ref:
        return default_sheet, ref
    sheet, cells = ref.rsplit("!", 1)
    if sheet.startswith("'") and sheet.endswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    return sheet, cells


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
