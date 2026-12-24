"""One shape's look copied onto others, as PowerPoint's Format Painter does: size, outline
shape, fill, line and text format. A request to make boxes "match" another one otherwise goes
through a script that rewrites whatever it touches; here each named part is copied exactly and
nothing else on the slide changes."""

from __future__ import annotations

import copy
from typing import Any

from coscribe_ooxml import assert_ooxml_valid
from pptx.oxml.xmlchemy import OxmlElement

from ..._file_locks import locked_by_path
from ..._pptx_shapes import inherits_frame, set_slide_box, slide_box
from . import toolkit_helpers as th
from .shape_description import describe_shape
from .toolkit_base import ToolkitBase

_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
PARTS = ("size", "shape", "fill", "line", "text")
# What the save check calls each part.
_FIELDS = {
    "size": ("width", "height"),
    "shape": ("geometry",),
    "fill": ("fill",),
    "line": ("line",),
    "text": ("text_format",),
}
_GEOMETRY = ("prstGeom", "custGeom")
_FILLS = ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")
# spPr's children in schema order; a copied part goes before the first later one.
_SPPR_ORDER = (
    "xfrm",
    *_GEOMETRY,
    *_FILLS,
    "ln",
    "effectLst",
    "effectDag",
    "scene3d",
    "sp3d",
    "extLst",
)
_RUN_ATTRS = ("sz", "b", "i", "u", "strike", "spc", "cap", "baseline")
_RUN_CHILDREN = ("ln", *_FILLS, "effectLst", "highlight", "latin", "ea", "cs", "sym")
_RUN_ORDER = (
    *_RUN_CHILDREN[:-4],
    "uLnTx",
    "uLn",
    "uFillTx",
    "uFill",
    *_RUN_CHILDREN[-4:],
    "hlinkClick",
    "hlinkMouseOver",
    "rtl",
    "extLst",
)
_BODY_ATTRS = ("anchor", "anchorCtr", "lIns", "tIns", "rIns", "bIns", "wrap", "vert")


# A style's references in schema order, with the index that draws nothing.
_UNUSED = {"lnRef": "0", "fillRef": "0", "effectRef": "0", "fontRef": "none"}


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


def _local(element: Any) -> str:
    return str(element.tag).rsplit("}", 1)[-1]


def _place(parent: Any, element: Any, order: tuple[str, ...]) -> None:
    """Insert `element` where the schema wants it among `parent`'s children."""
    rank = order.index(_local(element))
    for index, child in enumerate(parent):
        if _local(child) in order and order.index(_local(child)) > rank:
            parent.insert(index, element)
            return
    parent.append(element)


def _replace(source: Any, target: Any, names: tuple[str, ...], order: tuple[str, ...]) -> None:
    for child in [c for c in target if _local(c) in names]:
        target.remove(child)
    for child in [c for c in source if _local(c) in names]:
        _place(target, copy.deepcopy(child), order)


def _sp_pr(shape: Any) -> Any:
    found = shape._element.find(_q(_P, "spPr"))
    if found is None:
        raise ValueError(f"{shape.name!r} has no shape properties to copy (a picture or a table?)")
    return found


def _copy_reference(source: Any, target: Any, tag: str) -> None:
    """A shape without its own fill, line or font draws with one from its theme style, so that
    one reference comes along. The other references belong to parts nobody asked to copy."""
    new_style, old_style = (s._element.find(_q(_P, "style")) for s in (source, target))
    if old_style is None:
        if new_style is None:
            return
        old_style = OxmlElement("p:style")
        for name, unused in _UNUSED.items():
            reference = OxmlElement(f"a:{name}")
            reference.set("idx", unused)
            old_style.append(reference)
        target._element.find(_q(_P, "spPr")).addnext(old_style)
    if new_style is not None:
        reference = copy.deepcopy(new_style.find(_q(_A, tag)))
    else:
        reference = OxmlElement(f"a:{tag}")
        reference.set("idx", _UNUSED[tag])
    old_style.replace(old_style.find(_q(_A, tag)), reference)


def _match_attributes(source: Any, target: Any, names: tuple[str, ...]) -> None:
    for name in names:
        value = source.get(name)
        if value is None:
            target.attrib.pop(name, None)
        else:
            target.set(name, value)


def _first_run_props(shape: Any) -> tuple[Any, Any, Any]:
    body = shape._element.find(f".//{_q(_P, 'txBody')}")
    if body is None:
        raise ValueError(f"{shape.name!r} has no text whose format could be copied")
    runs = body.findall(f".//{_q(_A, 'rPr')}")
    props = runs[0] if runs else body.find(f".//{_q(_A, 'endParaRPr')}")
    paragraph = body.find(f".//{_q(_A, 'pPr')}")
    return body.find(_q(_A, "bodyPr")), paragraph, props


def _copy_text(source: Any, target: Any) -> None:
    body, paragraph, props = _first_run_props(source)
    target_body = target._element.find(f".//{_q(_P, 'txBody')}")
    if target_body is None:
        return
    if target._element.find(_q(_P, "spPr")) is not None:
        _copy_reference(source, target, "fontRef")
    target_body_pr = target_body.find(_q(_A, "bodyPr"))
    if body is not None and target_body_pr is not None:
        _match_attributes(body, target_body_pr, _BODY_ATTRS)
        fits = ("noAutofit", "normAutofit", "spAutoFit")
        _replace(body, target_body_pr, fits, (*fits, "scene3d", "sp3d", "flatTx", "extLst"))
    for target_paragraph in target_body.findall(_q(_A, "p")):
        align = paragraph.get("algn") if paragraph is not None else None
        p_pr = target_paragraph.find(_q(_A, "pPr"))
        if align is not None:
            if p_pr is None:
                p_pr = target_paragraph.makeelement(_q(_A, "pPr"), {})
                target_paragraph.insert(0, p_pr)
            p_pr.set("algn", align)
        elif p_pr is not None:
            p_pr.attrib.pop("algn", None)
        if props is None:
            continue
        for run in target_paragraph.iter(_q(_A, "r"), _q(_A, "fld")):
            if run.find(_q(_A, "rPr")) is None:
                run.insert(0, OxmlElement("a:rPr"))
        for run_props in target_paragraph.iter(_q(_A, "rPr"), _q(_A, "endParaRPr")):
            _match_attributes(props, run_props, _RUN_ATTRS)
            _replace(props, run_props, _RUN_CHILDREN, _RUN_ORDER)


def match_format(source: Any, target: Any, parts: tuple[str, ...]) -> None:
    """Copy `parts` of `source`'s look onto `target`, leaving everything else as it is."""
    if "size" in parts:
        _, _, width, height = slide_box(source)
        set_slide_box(target, width=width, height=height)
    if {"shape", "fill", "line"} & set(parts):
        source_pr, target_pr = _sp_pr(source), _sp_pr(target)
        if "shape" in parts:
            _replace(source_pr, target_pr, _GEOMETRY, _SPPR_ORDER)
        if "fill" in parts:
            _copy_reference(source, target, "fillRef")
            _replace(source_pr, target_pr, _FILLS, _SPPR_ORDER)
        if "line" in parts:
            _copy_reference(source, target, "lnRef")
            _replace(source_pr, target_pr, ("ln",), _SPPR_ORDER)
    if "text" in parts:
        _copy_text(source, target)


class FormatMatchMixin(ToolkitBase):
    @locked_by_path
    def match_pptx_shape_format(
        self,
        path: str,
        slide: int,
        source: str,
        targets: list[str],
        parts: list[str] | None = None,
    ) -> dict[str, object]:
        chosen = tuple(parts or PARTS)
        unknown = sorted(set(chosen) - set(PARTS))
        if unknown:
            raise ValueError(f"parts {unknown} are not among {list(PARTS)}")
        if not targets:
            raise ValueError("Name at least one target shape.")
        edit, file_path, target_slide = self._edit_slide(path, slide)
        model = th.get_shape_at_index(target_slide, slide, source)
        shapes = [(t, th.get_shape_at_index(target_slide, slide, t)) for t in targets]
        if any(shape._element is model._element for _, shape in shapes):
            raise ValueError("The source is among the targets; name the shapes to change only.")
        for _, shape in shapes:
            for part in chosen:
                for field in _FIELDS[part]:
                    edit.scope.request(slide, shape.shape_id, field)
            if "size" in chosen and inherits_frame(shape):
                edit.scope.frames(slide, shape.shape_id)
            match_format(model, shape, chosen)
        assert_ooxml_valid(target_slide.element, "CopyShapeFormat")
        return {
            **edit.commit(edit.files),
            "path": self._scope.relative(file_path),
            "slide": slide,
            "copied": list(chosen),
            "source": describe_shape(source, model),
            "targets": [describe_shape(t, shape) for t, shape in shapes],
        }
