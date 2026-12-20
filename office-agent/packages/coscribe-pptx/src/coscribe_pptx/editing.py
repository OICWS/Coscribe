"""Revision-bound edits to imported PPTX bytes. Publication belongs to the caller."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from coscribe_ooxml import assert_ooxml_valid
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.shapes.picture import CT_Picture

from .cells import apply_cell_edits
from .geometry import Bounds, apply_bounds
from .inspection import MAX_DECK_BYTES, inspect_deck
from .verification import EditScope

_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
MAX_ASSET_BYTES = 15 * 1024 * 1024
ASSET_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "GIF": ".gif", "WEBP": ".webp"}
LEGACY_RASTERS = {"BMP", "TIFF"}


def validated_picture(data: bytes, *, native: bool = False) -> dict[str, Any]:
    """The same content identity and intrinsic size for every insertion path."""
    if not data or len(data) > MAX_ASSET_BYTES:
        raise ValueError("invalid picture size")
    try:
        with Image.open(io.BytesIO(data)) as image:
            kind, (width, height) = image.format, image.size
            if (kind not in ASSET_FORMATS and kind not in LEGACY_RASTERS) or (
                native and kind == "WEBP"
            ):
                raise ValueError("unsupported picture")
            if width * height > 40_000_000:
                raise ValueError("picture too large")
            image.verify()
        with Image.open(io.BytesIO(data)) as decoded:
            decoded.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError("not a picture") from e
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "width": width,
        "height": height,
        "format": kind,
    }


def _xml(node: Any) -> bytes:
    return bytes(etree.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True))


def _picture(
    package: ZipFile, slide: Any, data: bytes, prs: Any, changes: dict[str, bytes], shape_id: int
) -> tuple[str, str, str]:
    record = validated_picture(data, native=True)
    suffix = record["format"].lower()
    width, height = record["width"], record["height"]
    scale = min(prs.slide_width / width, prs.slide_height / height) * 0.4
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    part = PurePosixPath(str(slide.part.partname).lstrip("/"))
    if part.parent != PurePosixPath("ppt/slides"):
        raise ValueError("nonstandard slide location")
    rels = str(part.parent / "_rels" / (part.name + ".rels"))
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    links = etree.fromstring(changes.get(rels) or package.read(rels), parser)
    types = etree.fromstring(
        changes.get("[Content_Types].xml") or package.read("[Content_Types].xml"), parser
    )
    uid = uuid.uuid4().hex
    media, rid = f"ppt/media/{uid}.{suffix}", f"rId{uid}"
    etree.SubElement(
        links,
        f"{{{etree.QName(links).namespace}}}Relationship",
        Id=rid,
        Type=_REL,
        Target="../" + media[4:],
    )
    etree.SubElement(
        types,
        f"{{{etree.QName(types).namespace}}}Override",
        PartName="/" + media,
        ContentType="image/" + suffix,
    )
    tree = slide.shapes._spTree
    factory: Any = CT_Picture.new_pic
    pic = factory(
        shape_id,
        f"Picture {shape_id}",
        "",
        rid,
        (prs.slide_width - w) // 2,
        (prs.slide_height - h) // 2,
        w,
        h,
    )
    tree.insert_element_before(pic, "p:extLst")
    changes.update({media: data, rels: _xml(links), "[Content_Types].xml": _xml(types)})
    return media, rels, "[Content_Types].xml"


class StaleRevision(ValueError):
    """The package or the requested slide no longer matches the caller's snapshot."""


@dataclass(frozen=True)
class EditOperation:
    """Cell text takes a value and zero-based row and col. Picture insertion takes bytes."""

    slide_id: int
    action: str
    shape_id: int | None = None
    value: str = ""
    image: bytes = b""
    row: int | None = None
    col: int | None = None
    bounds_emu: Bounds | None = None

    def __post_init__(self) -> None:
        if self.action == "bounds":
            if not isinstance(self.bounds_emu, Bounds) or self.value or self.image:
                raise ValueError("Expected shape bounds in EMUs")
        elif self.bounds_emu is not None:
            raise ValueError("Only bounds accepts geometry")
        if self.action == "cell":
            if (
                type(self.row) is not int
                or type(self.col) is not int
                or self.image
                or not isinstance(self.value, str)
            ):
                raise ValueError("Cell edits require integer coordinates and text")
        elif self.row is not None or self.col is not None:
            raise ValueError("Only a cell edit accepts coordinates")


@dataclass(frozen=True)
class EditResult:
    data: bytes
    revision: str
    affected: tuple[tuple[int, int], ...]
    changed_members: tuple[str, ...]
    diagnostics: tuple[str, ...] = ()
    receipt: dict[str, list[str]] = field(default_factory=dict)


def _change(slide: Any, op: EditOperation, scope: EditScope, number: int) -> None:
    shape = next((s for s in slide.shapes if s.shape_id == op.shape_id), None)
    if shape is None:
        raise ValueError("object already deleted")
    if op.bounds_emu is not None:
        apply_bounds(shape, scope, number, op.bounds_emu)
        return
    scope.request(number, shape.shape_id, op.action)
    if op.action == "text":
        if len(op.value) > 10000 or "\n" in op.value or "\r" in op.value:
            raise ValueError("single line required")
        shape._element.xpath("./p:txBody/a:p/a:r/a:t")[0].text = op.value
    elif op.action == "fill":
        if not re.fullmatch("#[0-9a-fA-F]{6}", op.value):
            raise ValueError("invalid colour")
        shape.fill.solid()
        colour: Any = RGBColor.from_string
        shape.fill.fore_color.rgb = colour(op.value[1:].upper())
    elif op.action == "delete":
        slide.shapes._spTree.remove(shape._element)
    else:
        raise ValueError("unsupported operation")


def edit_deck(
    data: bytes, expected_revision: str, operations: Sequence[EditOperation]
) -> EditResult:
    """Apply one ordered batch against original IDs. Any refusal raises before returning bytes."""
    if len(data) > MAX_DECK_BYTES or not operations:
        raise ValueError("oversized presentation or empty edit")
    if hashlib.sha256(data).hexdigest() != expected_revision:
        raise StaleRevision("presentation changed")
    prs: Any = Presentation(io.BytesIO(data))
    snapshot = inspect_deck(
        data,
        presentation=prs,
        include_cells=True,
        include_bounds=any(op.action == "bounds" for op in operations),
        slide_id=operations[0].slide_id if len(operations) == 1 else None,
    )
    if prs._element.sldIdLst is not None and not any(
        ref.id == operations[0].slide_id for ref in prs._element.sldIdLst
    ):
        raise StaleRevision("slide")
    if snapshot.reason:
        raise ValueError(snapshot.reason)
    # Accessing prs.slides renames parts on reordered decks.
    slides = {ref.id: prs.part.related_slide(ref.rId) for ref in prs._element.sldIdLst}
    scope = EditScope(prs)
    allowed = {(page.id, obj.id): obj.actions for page in snapshot.slides for obj in page.objects}
    tables: dict[tuple[int, int], list[EditOperation]] = {}
    changes: dict[str, bytes] = {}
    affected: dict[tuple[int, int], None] = {}
    pictures: dict[tuple[int, int], bytes] = {}
    last_id: dict[int, int] = {}
    out = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as package, ZipFile(out, "w", ZIP_DEFLATED) as result:
        for op in operations:
            sid, target = op.slide_id, op.shape_id
            if type(sid) is not int or sid not in slides:
                raise StaleRevision("slide")
            slide = slides[sid]
            number = scope.slides[str(slide.part.partname).lstrip("/")]
            if sid not in last_id:
                last_id[sid] = max(int(n) for n in slide.shapes._spTree.xpath(".//p:cNvPr/@id"))
            if op.action == "picture":
                if target is not None or op.value:
                    raise ValueError("picture requires only image bytes")
                last_id[sid] += 1
                target = last_id[sid]
                scope.consequences.update(_picture(package, slide, op.image, prs, changes, target))
                pictures[sid, target] = op.image
                scope.request(number, target, op.action)
            else:
                if (
                    type(target) is not int
                    or op.action not in allowed.get((sid, target), ())
                    or op.image
                ):
                    raise ValueError("unsupported object")
                if op.action == "cell":
                    tables.setdefault((sid, target), []).append(op)
                else:
                    _change(slide, op, scope, number)
            affected[sid, target] = None
        # Tables have no other permitted actions. Validate each complete batch once.
        for (sid, _), batch in tables.items():
            apply_cell_edits(slides[sid], scope, batch)
        for sid in last_id:
            slide = slides[sid]
            assert_ooxml_valid(slide._element, "Imported slide")
            changes[str(slide.part.partname).lstrip("/")] = _xml(slide._element)
        for member in package.infolist():
            if member.filename in changes and package.read(member) == changes[member.filename]:
                del changes[member.filename]
            if member.filename not in changes:
                result.writestr(member, package.read(member))
        for path, content in changes.items():
            result.writestr(path, content)
        result.comment = package.comment
    candidate = out.getvalue()
    if len(candidate) > MAX_DECK_BYTES:
        raise ValueError("presentation too large")
    receipt = scope.verify(data, candidate, changes)
    reopened: Any = Presentation(io.BytesIO(candidate))
    for (sid, target), image in pictures.items():
        page = reopened.slides.get(sid)
        pic = next(s for s in page.shapes if s.shape_id == target)
        if pic.image.blob != image:
            raise ValueError("picture relationship mismatch")
    return EditResult(
        candidate,
        hashlib.sha256(candidate).hexdigest(),
        tuple(affected),
        tuple(sorted(changes)),
        receipt=receipt,
    )
