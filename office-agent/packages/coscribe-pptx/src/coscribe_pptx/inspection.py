"""Capabilities of an imported PowerPoint package, without a render or a save."""

from __future__ import annotations

import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from typing import Any
from zipfile import ZipFile

from pptx import Presentation

from .cells import editable_table
from .geometry import Bounds, inspected_bounds
from .pictures import replaceable_picture
from .selection import SelectionNode, native_tree

MAX_DECK_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class ShapeSnapshot:
    id: int
    name: str
    text: str | None
    actions: tuple[str, ...]
    refusals: dict[str, str]
    bounds_emu: Bounds | None = None


@dataclass(frozen=True)
class SlideSnapshot:
    id: int
    objects: tuple[ShapeSnapshot, ...]
    actions: tuple[str, ...] = ("picture",)
    tree: tuple[SelectionNode, ...] = ()


@dataclass(frozen=True)
class DeckSnapshot:
    """A refusal applies to the whole deck. Shape IDs are local to their slide."""

    revision: str
    width_emu: int
    height_emu: int
    slides: tuple[SlideSnapshot, ...]
    reason: str | None = None


def _refusal(package: ZipFile) -> str | None:
    names = [name.lower() for name in package.namelist()]
    if "ppt/presentation.xml" not in package.namelist():
        return "Missing the presentation part."
    if len(set(names)) != len(names):
        return "Duplicate package parts."
    if b"modifyVerifier" in package.read("ppt/presentation.xml"):
        return "The presentation is protected against modification."
    if any(name.startswith("_xmlsignatures/") or name.endswith("vbaproject.bin") for name in names):
        return "Signed and macro-enabled presentations are read-only."
    return None


def _objects(
    slide: Any, include_cells: bool, include_bounds: bool, include_replacements: bool
) -> tuple[ShapeSnapshot, ...]:
    root = slide._element
    ids = Counter(int(n) for n in root.xpath(".//p:cNvPr/@id"))
    linked = set(root.xpath(".//@spid | .//a:stCxn/@id | .//a:endCxn/@id"))
    objects = []
    for shape in slide.shapes:
        el, number = shape._element, shape.shape_id
        simple = el.tag.endswith("}sp")
        text = None
        actions = []
        refusals = {}
        blocked = None
        if ids[number] != 1:
            blocked = "The shape ID is ambiguous on this slide."
        elif el.xpath(".//*[@noSelect='1' or @noSelect='true']"):
            blocked = "The shape is locked for selection."
        bounds = inspected_bounds(shape) if include_bounds and not blocked else None
        if bounds is not None:
            actions.append("bounds")
        if include_replacements and not blocked and replaceable_picture(shape):
            actions.append("replace_picture")
        if include_cells and not blocked and editable_table(shape):
            actions.append("cell")
        if simple and not blocked:
            runs = el.xpath("./p:txBody/a:p/a:r/a:t")
            if (
                len(runs) == 1
                and len(el.xpath("./p:txBody/a:p")) == 1
                and not el.xpath(".//a:fld | .//a:br | .//*[@noTextEdit='1' or @noTextEdit='true']")
            ):
                text = runs[0].text or ""
                actions.append("text")
            if not shape.is_placeholder and el.xpath("./p:spPr/a:prstGeom"):
                actions.append("fill")
        if (
            not blocked
            and (simple or el.tag.endswith("}pic"))
            and not shape.is_placeholder
            and str(number) not in linked
            and not el.xpath(".//a:extLst | .//p:extLst")
        ):
            actions.append("delete")
        if "text" not in actions:
            refusals["text"] = blocked or "Text needs one unlocked plain run."
        if "fill" not in actions:
            refusals["fill"] = blocked or "Fill needs a preset shape without a placeholder."
        if "delete" not in actions:
            refusals["delete"] = (
                blocked or "Only unlinked, plain shapes and pictures can be deleted."
            )
        objects.append(ShapeSnapshot(number, shape.name, text, tuple(actions), refusals, bounds))
    return tuple(objects)


def inspect_deck(
    data: bytes,
    *,
    presentation: Any = None,
    slide_id: int | None = None,
    include_tree: bool = False,
    include_cells: bool = False,
    include_bounds: bool = False,
    include_replacements: bool = False,
) -> DeckSnapshot:
    """Inspect package bytes. A preview host may reuse its parse of the same data.

    A targeted edit needs only one slide's shapes, but still checks the entire slide list.
    """
    revision = hashlib.sha256(data).hexdigest()
    if len(data) > MAX_DECK_BYTES:
        return DeckSnapshot(revision, 0, 0, (), "The presentation exceeds 64 MiB.")
    with ZipFile(io.BytesIO(data)) as package:
        reason = _refusal(package)
    if reason:
        return DeckSnapshot(revision, 0, 0, (), reason)
    prs = presentation if presentation is not None else Presentation(io.BytesIO(data))
    width, height = int(prs.slide_width or 0), int(prs.slide_height or 0)
    # Presentation.slides renames the package parts in memory. Follow the original relationships.
    refs = prs._element.sldIdLst
    if refs is None:
        return DeckSnapshot(revision, width, height, (), "The deck has no slides.")
    slides = [(ref.id, prs.part.related_slide(ref.rId)) for ref in refs]
    if len({n for n, _ in slides}) != len(slides) or len({s.part for _, s in slides}) != len(
        slides
    ):
        reason = "Ambiguous slide IDs or shared slide parts."
    # A converter can omit hidden slides and shift the indices of all following previews.
    elif any(s._element.get("show") in ("0", "false") for _, s in slides):
        reason = "Hidden slides may not match the rendered pages."
    elif not width or not height:
        reason = "The presentation has no slide size."
    if reason:
        return DeckSnapshot(revision, width, height, (), reason)
    if slide_id is not None:
        slides = [(n, s) for n, s in slides if n == slide_id]
    if not slides:
        return DeckSnapshot(revision, width, height, (), "No matching slide.")
    pages = []
    for number, slide in slides:
        objects = _objects(slide, include_cells, include_bounds, include_replacements)
        tree = native_tree(slide, {o.id: o.actions for o in objects}) if include_tree else ()
        pages.append(SlideSnapshot(number, objects, tree=tree))
    return DeckSnapshot(revision, width, height, tuple(pages))
