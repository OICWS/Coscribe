"""How a deck's text looks to its reader: each paragraph's format after what its placeholder,
layout, master and theme give it, and about how many lines it takes in its box. A file states only
what differs from those, so its own marks don't say whether two paragraphs look alike."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.simpletypes import ST_Coordinate, ST_Percentage

from .text_layout import Font, Paragraph, Run, line_count
from .xmlns import A_NS

_A = "{" + A_NS + "}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_EMU_PER_PT = 12700
_SIDES = {"lIns": 91440, "rIns": 91440, "tIns": 45720, "bIns": 45720}
_LINE_EM = 1.2
_BELOW_LETTERS_EM = 0.3
_TITLES = {"title", "ctrTitle"}
_SMALL_PRINT = {"dt", "ftr", "sldNum", "hdr"}
_ON = {"1", "true", "on"}
_FILLS = ("solidFill", "gradFill", "noFill", "pattFill", "blipFill")

Look = dict[str, str]


@dataclass(frozen=True)
class ShownRun:
    text: str
    look: Look


@dataclass
class ShownParagraph:
    text: str
    look: Look  # of the paragraph itself: bullet, indent, alignment, spacing
    runs: list[ShownRun] = field(default_factory=list)
    lines: int | None = None  # None where the box's width is not known


@dataclass
class ShownBody:
    paragraphs: list[ShownParagraph]
    # How much taller than its box the text is, in lines; None where that is not known.
    past: float | None = None
    # What the box itself is set to: its insets, wrapping and anchor, and `fit`, how it adjusts.
    box: Look = field(default_factory=dict)


class ShownTexts:
    """Reads the text bodies of one deck; layouts and masters are resolved once."""

    def __init__(self, deck: Any) -> None:
        self._defaults = deck._element.find(f"{_P}defaultTextStyle")
        self._fonts: dict[str, Look] = {}

    def of_shape(self, shape: Any) -> ShownBody:
        bodies, kind, master = _parents(shape)
        styles = [self._defaults]
        if master is not None:
            styles.append(master._element.find(f"{_P}txStyles/{_P}{kind}"))
        styles += [body.find(f"{_A}lstStyle") for body in reversed(bodies)]
        fonts = self._faces(master)
        box: dict[str, str] = {}
        for body in reversed(bodies):
            properties = body.find(f"{_A}bodyPr")
            if properties is not None:
                box |= {str(k): str(v) for k, v in properties.attrib.items()}
        fit = next((node for node in map(_fit, bodies) if node is not None), None)
        box["fit"] = etree.QName(fit).localname if fit is not None else ""
        if fit is not None and fit.get("fontScale"):
            box["fontScale"] = fit.get("fontScale")
        scale = float(ST_Percentage.from_xml(box.get("fontScale", "100000")))
        shown = [
            _paragraph(node, styles, fonts, scale)
            for node in bodies[0].findall(f"{_A}p")
        ]
        width, height = _size_on_slide(shape)
        # A box that grows with its text always holds it.
        return _measured(shown, width, None if box["fit"] == "spAutoFit" else height, box)

    def of_cell(self, cell: Any, width: int, slide: Any) -> ShownBody:
        """Without what the table's style adds, which python-pptx does not read."""
        fonts = self._faces(slide.slide_layout.slide_master)
        shown = [
            _paragraph(node, [self._defaults], fonts, 1.0)
            for node in cell.findall(f"{_A}txBody/{_A}p")
        ]
        return _measured(shown, width, None, {})

    def _faces(self, master: Any) -> Look:
        if master is None:
            return {}
        name = str(master.part.partname)
        if name not in self._fonts:
            faces: Look = {}
            try:
                theme = etree.fromstring(master.part.part_related_by(RT.THEME).blob)
                for role, tag in (("+mj", "majorFont"), ("+mn", "minorFont")):
                    for script, end in (("latin", "lt"), ("ea", "ea")):
                        face = theme.find(f".//{_A}{tag}/{_A}{script}")
                        if face is not None and face.get("typeface"):
                            faces[f"{role}-{end}"] = face.get("typeface")
            except (KeyError, ValueError, etree.XMLSyntaxError):
                pass
            self._fonts[name] = faces
        return self._fonts[name]


def _parents(shape: Any) -> tuple[list[Any], str, Any]:
    """The shape's text body and those it takes its format from, the nearest first."""
    bodies = [shape._element.find(f"{_P}txBody")]
    kind, at, seen = "otherStyle", shape, 0
    part = shape.part
    layout = getattr(part, "slide_layout", None)
    master = layout.slide_master if layout is not None else None
    if not shape.is_placeholder:
        return bodies, kind, master
    while at is not None and seen < 3:
        ph = at._element.find(f".//{_P}nvPr/{_P}ph")
        role = ph.get("type", "obj") if ph is not None else "obj"
        kind = (
            "titleStyle"
            if role in _TITLES
            else "otherStyle"
            if role in _SMALL_PRINT
            else "bodyStyle"
        )
        at, seen = getattr(at, "_base_placeholder", None), seen + 1
        body = at._element.find(f"{_P}txBody") if at is not None else None
        if body is not None:
            bodies.append(body)
    return bodies, kind, master


def _size_on_slide(shape: Any) -> tuple[Any, Any]:
    """Nothing for a member of a group that is drawn at another scale than its own frame says."""
    for group in shape._element.iterancestors(f"{_P}grpSp"):
        frame = group.find(f"{_P}grpSpPr/{_A}xfrm")
        ends = [frame.find(f"{_A}{tag}") if frame is not None else None for tag in ("ext", "chExt")]
        sizes = [dict(end.attrib) if end is not None else None for end in ends]
        if None in sizes or sizes[0] != sizes[1]:
            return None, None
    return shape.width, shape.height


def _fit(body: Any) -> Any:
    found = (body.find(f"{_A}bodyPr/{_A}{n}") for n in ("noAutofit", "normAutofit", "spAutoFit"))
    return next((node for node in found if node is not None), None)


def _paragraph(node: Any, styles: list[Any], fonts: Look, scale: float) -> ShownParagraph:
    own = node.find(f"{_A}pPr")
    level = int(own.get("lvl", "0")) if own is not None else 0
    look: Look = {}
    letters: Look = {}
    for style in styles:
        for name in ("defPPr", f"lvl{level + 1}pPr"):
            given = style.find(f"{_A}{name}") if style is not None else None
            if given is not None:
                look |= _paragraph_look(given)
                letters |= _letters(given.find(f"{_A}defRPr"))
    if own is not None:
        look |= _paragraph_look(own)
        letters |= _letters(own.find(f"{_A}defRPr"))
    look["level"] = str(level + 1)
    runs: list[ShownRun] = []
    for child in node:
        if child.tag == f"{_A}br":
            runs.append(ShownRun("\n", runs[-1].look if runs else {}))
        elif child.tag in (f"{_A}r", f"{_A}fld"):
            said = letters | _letters(child.find(f"{_A}rPr"))
            size = int(said.get("size", "1800")) / 100 * scale
            face = said.get("face", "+mn-lt")
            said |= {"size": f"{round(size, 2):g}", "face": fonts.get(face, face)}
            text = "".join(t.text or "" for t in child.iter(f"{_A}t"))
            runs.append(ShownRun(text, said))
    return ShownParagraph("".join(run.text for run in runs), look, runs)


def _paragraph_look(node: Any) -> Look:
    look = {
        name: str(node.get(attribute))
        for attribute, name in (("marL", "left"), ("indent", "indent"), ("algn", "align"))
        if node.get(attribute) is not None
    }
    for child in node:
        name = etree.QName(child).localname
        if name == "buNone":
            look["bullet"] = ""
        elif name == "buChar":
            look["bullet"] = child.get("char", "")
        elif name == "buAutoNum":
            look["bullet"] = f"numbers {child.get('type', '')}"
        elif name == "buBlip":
            look["bullet"] = "picture"
        elif name in ("lnSpc", "spcBef", "spcAft") and len(child):
            look[name] = f"{etree.QName(child[0]).localname} {child[0].get('val', '')}"
    return look


def _letters(node: Any) -> Look:
    if node is None:
        return {}
    look = {}
    for attribute, name in (("sz", "size"), ("u", "underline"), ("strike", "strike")):
        if node.get(attribute) is not None:
            look[name] = str(node.get(attribute))
    for attribute, name in (("b", "bold"), ("i", "italic")):
        if node.get(attribute) is not None:
            look[name] = "yes" if node.get(attribute) in _ON else ""
    latin = node.find(f"{_A}latin")
    if latin is not None and latin.get("typeface"):
        look["face"] = latin.get("typeface")
    for name in _FILLS:
        fill = node.find(f"{_A}{name}")
        if fill is not None:
            look["colour"] = _colour(fill) if name == "solidFill" and len(fill) else name
    if node.find(f"{_A}hlinkClick") is not None:
        look["link"] = "yes"
    return look


def _colour(fill: Any) -> str:
    tint = "".join(f" {etree.QName(c).localname} {c.get('val', '')}" for c in fill[0])
    return f"{fill[0].get('val') or etree.QName(fill[0]).localname}{tint}"


def _measured(
    shown: list[ShownParagraph], width: Any, height: Any, box: dict[str, str]
) -> ShownBody:
    if (
        not width
        or box.get("wrap") == "none"
        or box.get("vert", "horz") != "horz"
        or box.get("numCol", "1") != "1"
    ):
        return ShownBody(shown, box=box)
    inset = {side: _points(box.get(side, str(emu))) for side, emu in _SIDES.items()}
    room = width / _EMU_PER_PT - inset["lIns"] - inset["rIns"]
    tall, size = 0.0, 18.0
    for paragraph in shown:
        runs = [
            Run(r.text, Font(r.look.get("face", ""), _size(r), bold=bool(r.look.get("bold"))))
            for r in paragraph.runs
        ]
        size = max((_size(r) for r in paragraph.runs), default=size)
        indent = _points(paragraph.look.get("left", "0"))
        if room - indent < size:
            return ShownBody(shown, box=box)
        paragraph.lines = line_count(Paragraph(runs, size, indent=indent), room, 1.0)
        single = size * _LINE_EM
        spacing = paragraph.look.get("lnSpc", "")
        tall += paragraph.lines * _spaced(spacing, single, single)
        if paragraph is not shown[0]:
            tall += _spaced(paragraph.look.get("spcBef", ""), single, 0.0)
        if paragraph is not shown[-1]:
            tall += _spaced(paragraph.look.get("spcAft", ""), single, 0.0)
    if not height:
        return ShownBody(shown, box=box)
    # The box's lower inset is empty room, and so is the part of the last line below its letters.
    past = tall - _BELOW_LETTERS_EM * size - (height / _EMU_PER_PT - inset["tIns"])
    return ShownBody(shown, past / (size * _LINE_EM), box)


def _size(run: ShownRun) -> float:
    return float(run.look.get("size", "18"))


def _points(value: str) -> float:
    return float(ST_Coordinate.convert_from_xml(value)) / _EMU_PER_PT  # type: ignore[no-untyped-call]


def _spaced(said: str, single: float, otherwise: float) -> float:
    kind, _, value = said.partition(" ")
    if kind == "spcPts":
        return int(value) / 100
    if kind == "spcPct":
        return single * float(ST_Percentage.from_xml(value))
    return otherwise


def text_shapes(shapes: Any) -> Iterator[Any]:
    """Every shape that holds text, those inside groups included."""
    for shape in shapes:
        if hasattr(shape, "shapes"):
            yield from text_shapes(shape.shapes)
        elif shape._element.find(f"{_P}txBody") is not None:
            yield shape
