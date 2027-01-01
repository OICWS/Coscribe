"""Capabilities of an imported PowerPoint package, without a render or a save."""

from __future__ import annotations

import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from typing import Any
from zipfile import ZipFile

from pptx import Presentation

from . import native_format, native_frame
from .selection import SelectionNode, native_tree

MAX_DECK_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class ShapeSnapshot:
    id: int
    name: str
    text: str | None
    actions: tuple[str, ...]
    refusals: dict[str, str]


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


def _objects(slide: Any) -> tuple[ShapeSnapshot, ...]:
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
        if not blocked:
            actions.extend(native_frame.actions(el))
            if simple and native_format.available(el):
                actions.append("format")
        if "text" not in actions:
            refusals["text"] = blocked or "Text needs one unlocked plain run."
        if "fill" not in actions:
            refusals["fill"] = blocked or "Fill needs a preset shape without a placeholder."
        if "delete" not in actions:
            refusals["delete"] = (
                blocked or "Only unlinked, plain shapes and pictures can be deleted."
            )
        objects.append(ShapeSnapshot(number, shape.name, text, tuple(actions), refusals))
    return tuple(objects)


def inspect_deck(
    data: bytes,
    *,
    presentation: Any = None,
    slide_id: int | None = None,
    include_tree: bool = False,
) -> DeckSnapshot:
    """Inspect package bytes. A preview host may reuse its parse of the same data.

    A targeted edit needs only one slide's shapes, but still checks the entire slide list.
    """
    return _inspect(data, presentation, slide_id, include_tree, rendered=True)


def inspect_for_pages(data: bytes, presentation: Any) -> DeckSnapshot:
    """Only for verified page edits which never address a rendered page by number.

    A converter can skip hidden slides. The source editor uses the original
    XML relationship for every slide, including the hidden ones.
    """
    return _inspect(data, presentation, None, False, rendered=False)


def _inspect(
    data: bytes, presentation: Any, slide_id: int | None, include_tree: bool, *, rendered: bool
) -> DeckSnapshot:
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
    elif rendered and any(s._element.get("show") in ("0", "false") for _, s in slides):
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
        objects = _objects(slide)
        tree = native_tree(slide, {o.id: o.actions for o in objects}) if include_tree else ()
        pages.append(SlideSnapshot(number, objects, tree=tree))
    return DeckSnapshot(revision, width, height, tuple(pages))
