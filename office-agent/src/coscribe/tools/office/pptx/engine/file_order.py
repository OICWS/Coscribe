"""Bind the current slide list to the pages of the recorded generation."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any, NamedTuple
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from coscribe_pptx.inspection import inspect_for_pages
from coscribe_pptx.manifest import slide_digest
from coscribe_pptx.slide_drawing import drawing_digest, shape_keys, source_drawing
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .build import DeckChangedError


class Member(NamedTuple):
    id: int
    relationship: str
    part: str
    show: str | None


Order = tuple[Member, ...]


def slide_at(prs: Any, index: int) -> Any:
    # Presentation.slides renames parts to follow the new positions.
    ref = prs._element.sldIdLst[index]
    return prs.part.related_slide(ref.rId)


def _order(prs: Any) -> Order:
    members = []
    refs = prs._element.sldIdLst
    if refs is None:
        raise DeckChangedError("Missing PowerPoint slide list")
    for ref in refs:
        rel = prs.part.rels.get(ref.rId)
        if rel is None:
            raise DeckChangedError("Missing PowerPoint relationship")
        if rel.is_external or rel.reltype != RT.SLIDE:
            raise DeckChangedError("Not a slide relationship")
        slide = prs.part.related_slide(ref.rId)
        members.append(Member(ref.id, ref.rId, str(slide.part.partname), slide.element.get("show")))
    identities = (
        {m.id for m in members},
        {m.relationship for m in members},
        {m.part for m in members},
    )
    if not members or any(len(keys) != len(members) for keys in identities):
        raise DeckChangedError("Ambiguous PowerPoint slide identity")
    return tuple(members)


def verified_order(data: bytes) -> Order:
    prs = Presentation(BytesIO(data))
    snapshot = inspect_for_pages(data, prs)
    if snapshot.reason:
        raise DeckChangedError(snapshot.reason)
    _check_relationships(BytesIO(data))
    return _order(prs)


def _check_relationships(source: Path | BytesIO) -> None:
    # An OPC reader can collapse repeated relationship IDs while loading.
    with ZipFile(source) as z:
        rels = ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        if len({rel.get("Id") for rel in rels}) != len(rels):
            raise DeckChangedError("Ambiguous PowerPoint relationships")


def sources(prs: Any, record: dict[str, Any], deck: Path | None = None) -> list[int | None]:
    """One entry per actual slide. An added slide has no generated source."""
    if deck is not None:
        _check_relationships(deck)
    entries = record["pages"]
    order = _order(prs)
    if not any("powerpoint_id" in entry or "slide_part" in entry for entry in entries):
        # A legacy drawing proof also includes the native ID. A failed proof
        # cannot fall back to position, even when the slide count is unchanged.
        proofs = {e["drawing"]: i for i, e in enumerate(entries) if "drawing" in e}
        if len(proofs) != sum("drawing" in e for e in entries):
            raise DeckChangedError("Ambiguous drawing proof")
        resolved: list[int | None] = []
        for index, member in enumerate(order):
            slide = slide_at(prs, index)
            found = proofs.get(drawing_digest(slide))
            if found is None and proofs:
                found = proofs.get(source_drawing(slide, {}))
            if (
                not proofs
                and len(entries) == len(order)
                and member.id == 256 + index
                and slide_digest(slide) == entries[index]["slide"]
            ):
                found = index
            resolved.append(found)
        return resolved
    pages = {e.get("powerpoint_id"): i for i, e in enumerate(entries)}
    if len(pages) != len(entries) or any(type(k) is not int for k in pages):
        raise DeckChangedError("Ambiguous page identity")
    result = []
    for index, member in enumerate(order):
        source = pages.get(member.id)
        if source is not None:
            entry = entries[source]
            slide = slide_at(prs, index)
            # A new last slide can reuse the ID, relationship and part. A
            # pasted slide can share some of its template with the old page.
            # Reject it if all surviving evidence and more fit a different page.
            live = set(shape_keys(slide))
            shared = live.intersection(entry.get("shape_keys", ()))
            ambiguous = not shared or (
                shared != live
                and any(shared < live.intersection(e.get("shape_keys", ())) for e in entries)
            )
            if ambiguous and (
                not entry.get("drawing") or source_drawing(slide, entry) != entry["drawing"]
            ):
                source = None
        result.append(source)
    return result


def source_index(prs: Any, record: dict[str, Any], index: int, deck: Path | None = None) -> int:
    indices = sources(prs, record, deck)
    if index < 0 or index >= len(indices):
        raise IndexError(f"no slide {index + 1}")
    source = indices[index]
    if source is None:
        raise DeckChangedError("This slide has no verified source")
    return source
