"""Read the display style of an editable, single-run PowerPoint shape.

Point sizes and insets belong to the slide, independent of the preview's pixel
density. Only the slide's own text is editable, even when its style is inherited.
"""

from __future__ import annotations

from typing import Any

from lxml.etree import XMLSyntaxError
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsmap
from pptx.oxml.simpletypes import ST_Coordinate, ST_Percentage

_NS = nsmap("p", "a")
_INSETS = (("tIns", 3.6), ("rIns", 7.2), ("bIns", 3.6), ("lIns", 7.2))


def _run(style: dict[str, str], run: Any) -> None:
    if run is None:
        return
    for key in ("sz", "b", "i"):
        if key in run.attrib:
            style[key] = run.get(key)
    face = run.find("a:latin", _NS)
    if face is not None and face.get("typeface"):
        style["face"] = face.get("typeface")


def _paragraph(style: dict[str, str], props: Any) -> None:
    if props is None:
        return
    if "algn" in props.attrib:
        style["algn"] = props.get("algn")
    _run(style, props.find("a:defRPr", _NS))


def _list_style(style: dict[str, str], defaults: Any, level: int) -> None:
    if defaults is not None and len(defaults):
        _paragraph(style, defaults.find("a:defPPr", _NS))
        _paragraph(style, defaults.find(f"a:lvl{level}pPr", _NS))


def _body(style: dict[str, str], shape: Any, level: int) -> None:
    body = shape.element.find("p:txBody", _NS)
    if body is None:
        return
    props = body.find("a:bodyPr", _NS)
    if props is not None:
        for key in ("anchor", "wrap", "tIns", "rIns", "bIns", "lIns"):
            if key in props.attrib:
                style[key] = props.get(key)
        fit = props.find("a:normAutofit", _NS)
        if fit is not None:
            style["scale"] = fit.get("fontScale", "100000")
        elif any(props.find(key, _NS) is not None for key in ("a:noAutofit", "a:spAutoFit")):
            style.pop("scale", None)
    _list_style(style, body.find("a:lstStyle", _NS), level)


def _theme_fonts(master: Any) -> dict[str, str]:
    try:
        theme = parse_xml(master.part.part_related_by(RT.THEME).blob)
    except (KeyError, ValueError, XMLSyntaxError):
        return {}
    names = {}
    for ref, role in (("+mj-lt", "majorFont"), ("+mn-lt", "minorFont")):
        latin = theme.find(f".//a:fontScheme/a:{role}/a:latin", _NS)
        if latin is not None:
            names[ref] = latin.get("typeface", "")
    return names


class NativeTextStyles:
    """Resolve shared layout and theme defaults once per package read."""

    def __init__(self, prs: Any) -> None:
        self.defaults = prs._element.find("p:defaultTextStyle", _NS)
        self.inherited: dict[
            tuple[str, int | None, int], tuple[dict[str, str], dict[str, str]]
        ] = {}
        self.fonts: dict[str, dict[str, str]] = {}

    def _inherited(
        self, layout: Any, idx: int | None, level: int
    ) -> tuple[dict[str, str], dict[str, str]]:
        master = layout.slide_master
        if master.part.partname not in self.fonts:
            self.fonts[master.part.partname] = _theme_fonts(master)
        placeholder = layout.placeholders.get(idx=idx) if idx is not None else None
        base = placeholder._base_placeholder if placeholder is not None else None
        kind = "otherStyle"
        if base is not None:
            ph = base.element.find("p:nvSpPr/p:nvPr/p:ph", _NS)
            kind = {"title": "titleStyle", "body": "bodyStyle"}.get(ph.get("type"), kind)
        style: dict[str, str] = {}
        _list_style(style, self.defaults, level)
        _list_style(style, master.element.find(f"p:txStyles/p:{kind}", _NS), level)
        for parent in (base, placeholder):
            if parent is not None:
                _body(style, parent, level)
        return style, self.fonts[master.part.partname]

    def read(self, shape: Any) -> dict[str, Any] | None:
        try:
            return self._read(shape)
        except (KeyError, ValueError, OverflowError):
            # Unavailable templates or invalid style values must not hide the Office preview.
            return None

    def _read(self, shape: Any) -> dict[str, Any]:
        paragraph = shape.element.find("p:txBody/a:p", _NS)
        props = paragraph.find("a:pPr", _NS)
        level = int(props.get("lvl", "0")) + 1 if props is not None else 1
        ph = shape.element.find("p:nvSpPr/p:nvPr/p:ph", _NS)
        idx = int(ph.get("idx", "0")) if ph is not None else None
        layout = shape.part.slide_layout
        key = (layout.part.partname, idx, level)
        if key not in self.inherited:
            self.inherited[key] = self._inherited(layout, idx, level)
        defaults, fonts = self.inherited[key]
        style = defaults.copy()
        _body(style, shape, level)
        _paragraph(style, props)
        _run(style, paragraph.find("a:r/a:rPr", _NS))
        face = style.get("face", "")
        scale = ST_Percentage.from_xml(style.get("scale", "100000"))
        if not 0 < scale <= 1:
            raise ValueError("Invalid PowerPoint font scale")
        return {
            "fontSizePt": int(style.get("sz", "1800")) / 100 * scale,
            "fontFamily": fonts.get(face, "" if face.startswith("+") else face),
            "bold": style.get("b") in ("1", "true"),
            "italic": style.get("i") in ("1", "true"),
            "wrap": style.get("wrap") != "none",
            "align": {"ctr": "center", "r": "right"}.get(style.get("algn", ""), "left"),
            "anchor": {"ctr": "middle", "b": "bottom"}.get(style.get("anchor", ""), "top"),
            "insetsPt": [
                ST_Coordinate.from_xml(style[name]).pt if name in style else default
                for name, default in _INSETS
            ],
        }
