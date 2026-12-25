"""Change one property of how a native object looks or where it links, and nothing else.

A colour replaces the colour and keeps its opacity. A link gets another destination and keeps
its tooltip. Each function returns whether it changed anything, so that writing back what is
already there leaves the file alone."""

from __future__ import annotations

import copy
from typing import Any

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.xmlchemy import OxmlElement

from .theme import read_scheme_color
from .xmlns import A_NS, P_NS, R_NS

_A = "{" + A_NS + "}"
_P = "{" + P_NS + "}"
_RID = f"{{{R_NS}}}id"
_FILLS = tuple(
    _A + tag for tag in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")
)
_OPACITY = tuple(_A + tag for tag in ("alpha", "alphaMod", "alphaOff"))
_AFTER_SHAPE_FILL = ("a:ln", "a:effectLst", "a:effectDag", "a:scene3d", "a:sp3d", "a:extLst")
_AFTER_TEXT_FILL = (
    "a:effectLst", "a:effectDag", "a:highlight", "a:uLnTx", "a:uLn", "a:uFillTx", "a:uFill",
    "a:latin", "a:ea", "a:cs", "a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:rtl", "a:extLst",
)  # fmt: skip


def _same(left: Any, right: Any) -> bool:
    def canonical(node: Any) -> bytes:
        return bytes(etree.tostring(node, method="c14n", with_tail=False))

    return canonical(left) == canonical(right)


def _theme_colour(slide: Any, name: str) -> str | None:
    """What a theme colour shows as on this slide, or None where it is not simply the
    master's: a slide or layout can map colours itself or change the theme."""
    layout = getattr(slide, "slide_layout", None)
    if layout is None or any(
        layer.element.find(f"{_P}clrMapOvr/{_A}overrideClrMapping") is not None
        or any(rel.reltype == RT.THEME_OVERRIDE for rel in layer.part.rels.values())
        for layer in (slide, layout)
    ):
        return None
    master = layout.slide_master
    mapping = master.element.find(_P + "clrMap")
    slot = mapping.get(name, name) if mapping is not None else name
    try:
        theme = etree.fromstring(master.part.part_related_by(RT.THEME).blob)
    except KeyError:
        return None
    scheme = theme.find(f".//{_A}clrScheme")
    return read_scheme_color(scheme, slot) if scheme is not None else None


def _shows(colour: Any, wanted: str, slide: Any) -> bool:
    if any(child.tag not in _OPACITY for child in colour):
        return False
    value = colour.get("val", "")
    if colour.tag == _A + "schemeClr":
        value = _theme_colour(slide, value) or ""
    elif colour.tag != _A + "srgbClr":
        return False
    return bool(value.upper() == wanted.upper())


def _opacity(colour: Any) -> list[Any]:
    return [copy.deepcopy(n) for n in (colour if colour is not None else ()) if n.tag in _OPACITY]


def _stops(gradient: Any) -> list[Any]:
    """The colours of a gradient from its start to its end."""
    stops = gradient.findall(f"{_A}gsLst/{_A}gs")
    return [gs[0] for gs in sorted(stops, key=lambda gs: float(gs.get("pos", "0").rstrip("%")))]


def _ends(fill: Any, inherited: Any) -> tuple[Any, Any]:
    if fill is None:
        return inherited, inherited
    if fill.tag == _A + "solidFill" and len(fill):
        return fill[0], fill[0]
    if fill.tag == _A + "gradFill" and (stops := _stops(fill)):
        return stops[0], stops[-1]
    return None, None


def _colour(value: str, before: Any) -> Any:
    node = OxmlElement("a:srgbClr")
    node.set("val", value.upper())
    node.extend(_opacity(before))
    return node


def _put(parent: Any, fill: Any, new: Any, after: tuple[str, ...]) -> bool:
    if fill is None:
        parent.insert_element_before(new, *after)
    elif _same(fill, new):
        return False
    else:
        new.tail = fill.tail
        parent.replace(fill, new)
    return True


def _fill_of(parent: Any) -> Any:
    return next((child for child in parent if child.tag in _FILLS), None)


def _solid(
    parent: Any, value: str, slide: Any, after: tuple[str, ...], inherited: Any = None
) -> bool:
    fill = _fill_of(parent)
    first, _ = _ends(fill, inherited)
    if fill is not None and fill.tag == _A + "solidFill" and _shows(first, value, slide):
        return False
    if fill is not None and fill.tag == _A + "gradFill":
        opacities = {tuple(etree.tostring(n) for n in _opacity(c)) for c in _stops(fill)}
        if len(opacities) > 1:
            raise ValueError(
                "This gradient fades from one transparency to another, which one colour can't "
                "keep. Give two colours to keep the fade."
            )
    new = OxmlElement("a:solidFill")
    new.append(_colour(value, first))
    return _put(parent, fill, new, after)


def _style_colour(shape: Any) -> Any:
    """The colour that the shape's style gives it while it has no fill of its own."""
    reference = shape._element.find(f"{_P}style/{_A}fillRef")
    return reference[0] if reference is not None and len(reference) else None


def set_fill(shape: Any, value: str) -> bool:
    props = shape._element.spPr
    return _solid(props, value, shape.part.slide, _AFTER_SHAPE_FILL, _style_colour(shape))


def set_gradient(shape: Any, first: str, second: str, angle: int) -> bool:
    """A linear gradient of exactly these two colours. `angle` is in 60,000ths of a degree."""
    props = shape._element.spPr
    fill = _fill_of(props)
    was_gradient = fill is not None and fill.tag == _A + "gradFill"
    new = OxmlElement("a:gradFill")
    if was_gradient:
        new.attrib.update(fill.attrib)
    else:
        new.set("rotWithShape", "1")
    stops = OxmlElement("a:gsLst")
    new.append(stops)
    ends = _ends(fill, _style_colour(shape))
    for position, value, before in zip(("0", "100000"), (first, second), ends, strict=True):
        stop = OxmlElement("a:gs")
        stop.set("pos", position)
        kept = before is not None and _shows(before, value, shape.part.slide)
        stop.append(copy.deepcopy(before) if kept else _colour(value, before))
        stops.append(stop)
    line = OxmlElement("a:lin")
    line.set("ang", str(angle % 21_600_000))
    old_line = fill.find(_A + "lin") if was_gradient else None
    line.set("scaled", old_line.get("scaled", "0") if old_line is not None else "0")
    new.append(line)
    return _put(props, fill, new, _AFTER_SHAPE_FILL)


def set_cell_fill(cell: Any, value: str, slide: Any) -> bool:
    return _solid(cell._tc.get_or_add_tcPr(), value, slide, ("a:headers", "a:extLst"))


def set_text_colour(shape: Any, value: str) -> bool:
    """Colour the shape's words, page numbers and dates."""
    lines = shape._element.iterfind(f"{_P}txBody/{_A}p")
    return any([set_paragraph_colour(line, value, shape.part.slide) for line in lines])


def set_paragraph_colour(paragraph: Any, value: str, slide: Any) -> bool:
    changed = False
    for piece in paragraph:
        if piece.tag not in (_A + "r", _A + "fld"):
            continue
        look = piece.find(_A + "rPr")
        if look is None:
            look = OxmlElement("a:rPr")
            piece.insert(0, look)
        changed |= _solid(look, value, slide, _AFTER_TEXT_FILL)
    return changed


def uncoloured_objects(shape: Any) -> int:
    """Equations and other objects among the words, which a text colour does not reach."""
    known = {_A + tag for tag in ("pPr", "r", "br", "fld", "endParaRPr")}
    children = shape._element.iterfind(f"{_P}txBody/{_A}p/*")
    return sum(isinstance(child.tag, str) and child.tag not in known for child in children)


def set_link(holder: Any, part: Any, destination: str | Any) -> bool:
    """Point a shape's `cNvPr` or a run's `rPr` at a web address or at a slide part."""
    external = isinstance(destination, str)
    action = None if external else "ppaction://hlinksldjump"
    kind = RT.HYPERLINK if external else RT.SLIDE
    link = holder.find(_A + "hlinkClick")
    rid = link.get(_RID) if link is not None else None
    if rid in part.rels:
        relation = part.rels[rid]
        now = relation.target_ref if relation.is_external else relation.target_part
        same_action = (link.get("action") or None) == action
        if relation.reltype == kind and now == destination and same_action:
            return False
        # Other links may use the same relationship. Drop it only with its last user.
        part.drop_rel(rid)
    new = part.relate_to(destination, kind, is_external=external)
    if link is None:
        link = OxmlElement("a:hlinkClick")
        if holder.tag == _P + "cNvPr":
            holder.insert(0, link)
        else:
            holder.insert_element_before(link, "a:hlinkMouseOver", "a:rtl", "a:extLst")
    link.set(_RID, new)
    link.attrib.pop("invalidUrl", None)
    if action is None:
        link.attrib.pop("action", None)
    else:
        link.set("action", action)
    return True
