"""Project a formatting selection back onto its exact SVG text and native runs."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from coscribe_pptx import convert_page
from coscribe_pptx.section_format import Section, read_style, text_element
from coscribe_pptx.text_layout import Run
from coscribe_pptx.verification import VerificationError
from lxml import etree

from .object_ids import bind_ids
from .svg_objects import Change, Changed, _box, _style
from .svg_text import SVG, canonical, find_owners, parse

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_PAINT = {"fill", "font-weight", "font-style", "text-decoration"}


class Ink(NamedTuple):
    bold: bool
    italic: bool
    underline: bool
    colour: str


@dataclass(frozen=True)
class Selection:
    page: Changed
    # The visible words and attributes at each character, independent of
    # whether the section represents them with a span or a paragraph style.
    letters: tuple[tuple[str, Ink], ...]


def _runs(node: etree._Element) -> list[Run]:
    section = Section(None, "", "000000")
    text = text_element(node, read_style(node, "text"), section)
    return text.paragraphs[0].runs if len(text.paragraphs) == 1 else []


def _letters(runs: list[Run]) -> tuple[tuple[str, Ink], ...]:
    result: list[tuple[str, Ink]] = []
    for run in runs:
        ink = Ink(run.font.bold, run.font.italic, run.underline, run.colour)
        result.extend((c, ink) for c in run.text.replace("\u00a0", " "))
    return tuple(result)


def _plain(runs: list[Run]) -> list[tuple[str, str, float, float]]:
    return [
        (c, r.font.family, r.font.size, r.font.tracking)
        for r in runs
        for c in r.text.replace("\u00a0", " ")
    ]


def _selection(
    before: etree._Element, after: etree._Element
) -> tuple[etree._Element, list[Run]] | None:
    if len(before) != len(after):
        return None
    pairs = [(a, b) for a, b in zip(before, after, strict=True) if canonical(a) != canonical(b)]
    if len(pairs) != 1:
        return None
    old, new = pairs[0]
    if old.tag != "p" or new.tag != old.tag or old.tail != new.tail:
        return None
    # Without a range the toolbar changes the paragraph's weight or slant.
    # Compare those per character too, but keep all other attributes exact.
    if old.attrib != new.attrib:
        left, right = _style(old), _style(new)
        for prop in ("font-weight", "font-style"):
            left.pop(prop, None)
            right.pop(prop, None)
        if left != right or "style" not in new.attrib:
            return None
        attributes = dict(new.attrib)
        attributes["style"] = old.get("style", "")
        if attributes != old.attrib:
            return None
    saved, wanted = _runs(old), _runs(new)
    if not wanted or _plain(saved) != _plain(wanted) or _letters(saved) == _letters(wanted):
        return None
    after.replace(new, deepcopy(old))
    return (old, wanted) if canonical(after) == canonical(before) else None


def _write(leaf: etree._Element, runs: list[Run]) -> bool:
    # Do not flatten positioned lines, named spans, script-specific fonts or
    # a decoration the selection cannot represent.
    if leaf.tag != SVG + "text" or "line-through" in leaf.get("text-decoration", ""):
        return False
    for child in leaf:
        if (
            child.tag != SVG + "tspan"
            or len(child)
            or set(child.attrib) - _PAINT
            or "line-through" in child.get("text-decoration", "")
        ):
            return False
    original = "".join(leaf.itertext())
    if not original or original.replace("\u00a0", " ") != "".join(c for c, _ in _letters(runs)):
        return False
    if not len(leaf):
        leaf.set("data-shared-script", "1")
    leaf.text = None
    for child in list(leaf):
        leaf.remove(child)
    offset = 0
    for run in runs:
        span = etree.SubElement(leaf, SVG + "tspan")
        span.set("font-weight", "bold" if run.font.bold else "normal")
        span.set("font-style", "italic" if run.font.italic else "normal")
        span.set("text-decoration", "underline" if run.underline else "none")
        span.set("fill", "#" + run.colour)
        span.text = original[offset : offset + len(run.text)]
        offset += len(run.text)
    return True


def _measure(old: etree._Element, made: etree._Element, runs: list[Run]) -> Change | None:
    if made.tag != "p" or made.tail != old.tail:
        return None
    style, projected = _style(old), _style(made)
    before, after = _box(style), _box(projected)
    if before is None or after is None:
        return None
    # The converter takes the first run as the base style. The effective
    # attributes of every character (including that first run) must agree.
    for prop in ("font-weight", "font-style", "color"):
        style.pop(prop, None)
        projected.pop(prop, None)
    actual = _runs(made)
    if style != projected or _plain(runs) != _plain(actual) or _letters(runs) != _letters(actual):
        return None
    anchor = {"right": 1.0, "center": 0.5}.get(style.get("text-align", ""), 0.0)
    left = before[0] + (before[2] - after[2]) * anchor
    if abs(after[0] - left) > 0.02 or after[1::2] != before[1::2]:
        return None
    made.set("style", old.get("style", ""))
    if made.attrib != old.attrib:
        return None
    return Change(old.attrib["id"], before, after, is_text=True)


def project(
    page: Path, slide: str, original: str, submitted: str, root: Path, scale: float
) -> Selection | None:
    before = parse(original)
    bind_ids(before, slide)
    pair = _selection(before, parse(submitted))
    if pair is None:
        return None
    old, runs = pair
    key = old.attrib["id"]
    svg = parse(page.read_text(encoding="utf-8"))
    owners = find_owners(svg, page, slide, root, before, tags=("text",))
    if owners is None or key not in owners:
        return None
    leaf = owners[key]
    if leaf.get("id") is None:
        if any(n.get("id") == key for n in svg.iter()):
            return None
        leaf.set("id", key)
    labelled = etree.tostring(svg, encoding="unicode")
    if not _write(leaf, runs):
        return None
    updated = etree.tostring(svg, encoding="unicode")
    try:
        rendered, _ = convert_page(updated, svg_dir=page.parent, resource_root=root)
    except (ValueError, SyntaxError):
        return None
    actual = parse(rendered)
    bind_ids(actual, slide)
    index = before.index(old)
    if len(before) != len(actual):
        return None
    change = _measure(old, actual[index], runs)
    actual[index] = deepcopy(old)
    if change is None or canonical(actual) != canonical(before):
        return None
    return Selection(Changed(updated, labelled, (change,), scale), _letters(runs))


def _native(body: Any) -> tuple[list[tuple[str, bytes]], list[tuple[str, Ink]]]:
    """Remove only the runs. Compare every word, the other run properties at
    each character and the XML left behind, including paragraph settings."""
    fixed: list[tuple[str, bytes]] = []
    letters: list[tuple[str, Ink]] = []
    for node in list(body.iterfind(f"{_A}p/{_A}r")):
        text, look = node.find(_A + "t"), node.find(_A + "rPr")
        if text is None or not text.text or look is None:
            raise VerificationError("PowerPoint save refused, missing run.")
        colour = look.find(f"{_A}solidFill/{_A}srgbClr")
        if colour is None or not colour.get("val"):
            raise VerificationError("PowerPoint save refused, missing run colour.")
        if (
            look.get("b", "0") not in {"0", "1"}
            or look.get("i", "0") not in {"0", "1"}
            or look.get("u", "none") not in {"none", "sng"}
        ):
            raise VerificationError("PowerPoint save refused, unsupported run.")
        ink = Ink(
            look.attrib.pop("b", "0") == "1",
            look.attrib.pop("i", "0") == "1",
            look.attrib.pop("u", "none") == "sng",
            colour.attrib.pop("val"),
        )
        value = text.text
        # Splitting before a space makes the compiler mark that boundary
        # explicitly. Compare the literal spaces in the character stream.
        space = "{http://www.w3.org/XML/1998/namespace}space"
        if value.strip(" ") != value and text.get(space) == "preserve":
            del text.attrib[space]
        text.text = None
        rest = canonical(node)
        fixed.extend((c, rest) for c in value)
        letters.extend((c, ink) for c in value.replace("\u00a0", " "))
        node.getparent().remove(node)
    return fixed, letters


def apply(selection: Selection, shape: Any, projected: Any, px: float) -> None:
    old = shape.find(_P + "txBody")
    new = projected.find(_P + "txBody")
    if old is None or new is None:
        raise VerificationError("PowerPoint save refused, missing text.")
    left, right = deepcopy(old), deepcopy(new)
    original, _ = _native(left)
    actual, letters = _native(right)
    if (
        original != actual
        or tuple(letters) != selection.letters
        or canonical(left) != canonical(right)
    ):
        raise VerificationError("PowerPoint save refused, unexpected text or formatting.")
    change = selection.page.changes[0]
    name = projected.find(f"./*/{_P}cNvPr").get("name")
    owner = shape.find(f"./*/{_P}cNvPr")
    if name not in {owner.get("name"), change.key}:
        raise VerificationError("PowerPoint save refused, unexpected text name.")
    owner.set("name", name)
    # Apply only the independently measured horizontal edges. No other
    # transform or neighbouring object can change in the native comparison.
    for tag, attr, index in (("off", "x", 0), ("ext", "cx", 2)):
        path = f"{_P}spPr/{_A}xfrm/{_A}{tag}"
        prior, measured = shape.find(path), projected.find(path)
        if prior is None or measured is None:
            raise VerificationError("PowerPoint save refused, missing text frame.")
        delta = int(measured.get(attr)) - int(prior.get(attr))
        if abs(delta / px - (change.after[index] - change.before[index])) > 0.05:
            raise VerificationError("PowerPoint save refused, unexpected text frame.")
        prior.set(attr, measured.get(attr))
    shape.replace(old, deepcopy(new))
