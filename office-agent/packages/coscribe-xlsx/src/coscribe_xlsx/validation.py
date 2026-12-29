"""Validate the input and candidate Excel XML on private trees, without file contents in errors."""

from __future__ import annotations

from functools import lru_cache
from importlib.resources import files
from threading import Lock
from typing import Any

from .package import EditRefused, Source, xml
from .parts import NAMESPACE as S

_CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}chartSpace"
_IGNORABLE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_LOCK = Lock()


@lru_cache
def _schema(name: str) -> Any:
    from lxml import etree

    path = files("coscribe_xlsx_schemas").joinpath("transitional").joinpath(name)
    return etree.XMLSchema(etree.parse(str(path)))


def _valid(root: Any, schema: str) -> bool:
    from lxml import etree

    # Excel writes xml:space on preserved strings. The Ecma text type is a simple
    # string, so check the XML attribute here and validate its contents as text.
    for node in root.iter(S + "t"):
        if node.attrib.pop(_SPACE, "default") not in ("default", "preserve"):
            return False
    # MCE permits a reader to ignore extensions outside the base format. The
    # unmodified trees (including all extensions) still go through the exact diff.
    for prefix in root.attrib.pop(_IGNORABLE, "").split():
        uri = root.nsmap.get(prefix)
        if not uri or not uri.startswith("http://schemas.microsoft.com/office/"):
            return False
        etree.strip_elements(root, f"{{{uri}}}*", with_tail=False)
        etree.strip_attributes(root, f"{{{uri}}}*")
    with _LOCK:
        return bool(_schema(schema).validate(root))


def validate(source: Source, *, original: bool) -> None:
    for part, raw in source.entries.items():
        if not part.endswith(".xml") and part not in source.charts:
            continue
        root = xml(raw)
        if part in source.charts:
            valid = root.tag == _CHART and _valid(root, "dml-chart.xsd")
        elif str(root.tag).startswith(S):
            valid = _valid(root, "sml.xsd")
        else:
            continue
        if not valid:
            where = "original Excel file" if original else "edited Excel copy"
            raise EditRefused(f"The {where} has a format error in its workbook or chart XML.")
