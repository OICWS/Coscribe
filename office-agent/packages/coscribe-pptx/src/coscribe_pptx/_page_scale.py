"""Fit an SVG page into a mixed deck after layout, once all lengths have Office units."""

from __future__ import annotations

from typing import Any

from lxml import etree

# Only physical dimensions. Path coordinates are in the shape's own coordinate
# system. Angles, percentages, series values and the embedded workbook stay intact.
_LENGTHS = {
    "off": "x y",
    "ext": "cx cy",
    "chOff": "x y",
    "chExt": "cx cy",
    "gridCol": "w",
    "tr": "h",
    "tcPr": "marL marR marT marB",
    "bodyPr": "lIns rIns tIns bIns",
    "pPr": "marL marR indent",
    "spcPts": "val",
    "outerShdw": "dist blurRad",
    "innerShdw": "dist blurRad",
    "glow": "rad",
    **dict.fromkeys(("ln", "lnL", "lnR", "lnT", "lnB", "lnTlToBr", "lnBlToTr"), "w"),
    **dict.fromkeys(("rPr", "defRPr", "endParaRPr"), "sz spc kern"),
}
_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_ATTRIBUTES = {_DRAWING + key: names.split() for key, names in _LENGTHS.items()}
_STYLE = "{http://schemas.microsoft.com/office/drawing/2012/chartStyle}"
for _name in ("defRPr", "bodyPr"):
    _ATTRIBUTES[_STYLE + _name] = _ATTRIBUTES[_DRAWING + _name]


def scale_drawing(root: Any, factor: float) -> None:
    for node in root.iter():
        for key in _ATTRIBUTES.get(node.tag, ()):
            if (value := node.get(key)) is not None:
                node.set(key, str(round(int(value) * factor)))


def scale_charts(parts: dict[str, bytes], factor: float) -> None:
    # Charts keep their type sizes and strokes in a related XML part.
    for name, blob in parts.items():
        if name.startswith("ppt/charts/") and name.endswith(".xml"):
            root = etree.fromstring(blob)
            scale_drawing(root, factor)
            # Chart marker diameters are whole points, with a two-point minimum.
            for size in root.iterfind(f".//{_CHART}marker/{_CHART}size"):
                size.set("val", str(max(2, round(int(size.attrib["val"]) * factor))))
            parts[name] = etree.tostring(root, encoding="UTF-8", xml_declaration=True)
