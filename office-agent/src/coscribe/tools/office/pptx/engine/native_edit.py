"""Targeted edits to an imported package. Never rebuild an imported deck from a preview."""

from __future__ import annotations

import hashlib
import io
import re
import threading
import uuid
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from coscribe_pptx._ooxml_validate import assert_ooxml_valid
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.shapes.picture import CT_Picture

from ...._file_locks import file_lock, write_atomically
from .view import pages_folder
from .view_edit import MAX_ASSET_BYTES, SlideChanged

_LIMIT = 64 * 1024 * 1024
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"


@dataclass
class _History:
    version: str
    undo: list[bytes] = field(default_factory=list)
    redo: list[bytes] = field(default_factory=list)


# Original files stay in memory only and never cross conversation boundaries.
_recent: OrderedDict[tuple[str, Path], _History] = OrderedDict()
_guard = threading.Lock()


def _history(key: tuple[str, Path], version: str) -> _History:
    with _guard:
        old = _recent.get(key)
        if old and old.version == version:
            return _History(version, old.undo.copy(), old.redo.copy())
        return _History(version)


def _remember(key: tuple[str, Path], history: _History) -> None:
    with _guard:
        _recent[key] = history
        _recent.move_to_end(key)
        while sum(len(b) for h in _recent.values() for b in h.undo + h.redo) > 2 * _LIMIT:
            if len(_recent) > 1:
                _recent.popitem(last=False)
            else:
                stack = history.undo if len(history.undo) > len(history.redo) else history.redo
                stack.pop(0)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _supported(package: ZipFile) -> bool:
    names = [name.lower() for name in package.namelist()]
    if "ppt/presentation.xml" not in package.namelist():
        return False
    if b"modifyVerifier" in package.read("ppt/presentation.xml"):
        return False
    return len(set(names)) == len(names) and not any(
        name.startswith("_xmlsignatures/") or name.endswith("vbaproject.bin") for name in names
    )


def _objects(slide: Any) -> list[dict[str, Any]]:
    root = slide._element
    ids = Counter(root.xpath(".//p:cNvPr/@id"))
    linked = set(root.xpath(".//@spid | .//a:stCxn/@id | .//a:endCxn/@id"))
    objects = []
    for shape in slide.shapes:
        el, number = shape._element, shape.shape_id
        simple = el.tag.endswith("}sp")
        unique = ids[str(number)] == 1
        allowed = unique and not el.xpath(".//*[@noSelect='1' or @noSelect='true']")
        actions: list[str] = []
        item = {"id": number, "name": shape.name, "actions": actions}
        if simple and allowed:
            runs = el.xpath("./p:txBody/a:p/a:r/a:t")
            if (
                len(runs) == 1
                and len(el.xpath("./p:txBody/a:p")) == 1
                and not el.xpath(".//a:fld | .//a:br | .//*[@noTextEdit='1' or @noTextEdit='true']")
            ):
                item["text"] = runs[0].text or ""
                actions.append("text")
            if not shape.is_placeholder and el.xpath("./p:spPr/a:prstGeom"):
                actions.append("fill")
        if (
            allowed
            and (simple or el.tag.endswith("}pic"))
            and not shape.is_placeholder
            and str(number) not in linked
            and not el.xpath(".//a:extLst | .//p:extLst")
        ):
            actions.append("delete")
        objects.append(item)
    return objects


def capabilities(deck: Path, owner: str, prs: Any, data: bytes) -> dict[str, Any] | None:
    if len(data) > _LIMIT:
        return None
    with ZipFile(io.BytesIO(data)) as package:
        if not _supported(package):
            return None
    # A PDF converter may omit hidden slides. Do not map the visible pages by index then.
    if any(slide._element.get("show") in ("0", "false") for slide in prs.slides):
        return None
    version = _digest(data)
    history = _history((owner, deck.resolve()), version)
    return {
        "version": version,
        "ratio": (prs.slide_width or 1) / (prs.slide_height or 1),
        "undo": bool(history.undo),
        "redo": bool(history.redo),
        "slides": [{"id": slide.slide_id, "objects": _objects(slide)} for slide in prs.slides],
    }


def _xml(node: Any) -> bytes:
    return bytes(etree.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True))


def _picture(package: ZipFile, slide: Any, name: str, data: bytes, prs: Any) -> dict[str, bytes]:
    if not data or len(data) > MAX_ASSET_BYTES:
        raise ValueError("invalid image size")
    try:
        opened = Image.open(io.BytesIO(data))
    except Image.DecompressionBombError as exc:
        raise ValueError("picture too large") from exc
    with opened as image:
        suffix = {"PNG": "png", "JPEG": "jpeg", "GIF": "gif"}.get(image.format or "")
        if not suffix or image.width * image.height > 40_000_000:
            raise ValueError("unsupported picture")
        scale = min(prs.slide_width / image.width, prs.slide_height / image.height) * 0.4
        w, h = max(1, round(image.width * scale)), max(1, round(image.height * scale))
        image.verify()
    part = PurePosixPath(name)
    if part.parent != PurePosixPath("ppt/slides"):
        raise ValueError("nonstandard slide location")
    rels = str(part.parent / "_rels" / (part.name + ".rels"))
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    links = etree.fromstring(package.read(rels), parser)
    types = etree.fromstring(package.read("[Content_Types].xml"), parser)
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
    shape_id = max(int(n) for n in tree.xpath(".//p:cNvPr/@id")) + 1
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
    return {media: data, rels: _xml(links), "[Content_Types].xml": _xml(types)}


def _patch(data: bytes, slide_id: int, target: int, action: str, value: str, image: bytes) -> bytes:
    prs: Any = Presentation(io.BytesIO(data))
    # Presentation.slides renames the package parts in memory. Resolve the original relationship.
    refs = [ref for ref in prs._element.sldIdLst if ref.id == slide_id]
    if len(refs) != 1:
        raise SlideChanged("slide")
    part = prs.part.related_part(refs[0].rId)
    slide, name = part.slide, str(part.partname).lstrip("/")
    if any(
        prs.part.related_part(ref.rId).slide._element.get("show") in ("0", "false")
        for ref in prs._element.sldIdLst
    ):
        raise ValueError("hidden slide")
    out = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as package, ZipFile(out, "w", ZIP_DEFLATED) as result:
        if not _supported(package):
            raise ValueError("protected presentation")
        changes = {}
        if action == "picture":
            changes = _picture(package, slide, name, image, prs)
        else:
            item = next((item for item in _objects(slide) if item["id"] == target), None)
            if not item or action not in item["actions"]:
                raise ValueError("unsupported object")
            shape = next(s for s in slide.shapes if s.shape_id == target)
            if action == "text":
                if len(value) > 10000 or "\n" in value or "\r" in value:
                    raise ValueError("single line required")
                shape._element.xpath("./p:txBody/a:p/a:r/a:t")[0].text = value
            elif action == "fill":
                if not re.fullmatch("#[0-9a-fA-F]{6}", value):
                    raise ValueError("invalid colour")
                shape.fill.solid()
                colour: Any = RGBColor.from_string
                shape.fill.fore_color.rgb = colour(value[1:].upper())
            else:
                slide.shapes._spTree.remove(shape._element)
        assert_ooxml_valid(slide._element, "Imported slide")
        changes[name] = _xml(slide._element)
        for member in package.infolist():
            if member.filename not in changes:
                result.writestr(member, package.read(member))
        for path, content in changes.items():
            result.writestr(path, content)
        result.comment = package.comment
    return out.getvalue()


def edit_native(
    deck: Path,
    owner: str,
    version: str,
    slide_id: int,
    target: int,
    action: str,
    value: str = "",
    image: bytes = b"",
) -> dict[str, Any]:
    with file_lock(deck):
        if pages_folder(deck) is not None or deck.stat().st_size > _LIMIT:
            raise ValueError("not an editable imported deck")
        data = deck.read_bytes()
        if _digest(data) != version:
            raise SlideChanged(deck.name)
        key = owner, deck.resolve()
        history = _history(key, version)
        if action in ("undo", "redo"):
            past, future = history.undo, history.redo
            if action == "redo":
                past, future = future, past
            if not past:
                raise ValueError("no previous revision")
            new = past.pop()
            future.append(data)
        else:
            new = _patch(data, slide_id, target, action, value, image)
            history.undo.append(data)
            history.redo.clear()
        if len(new) > _LIMIT:
            raise ValueError("presentation too large")
        Presentation(io.BytesIO(new))

        def publish(tmp: Path) -> None:
            tmp.write_bytes(new)
            if _digest(deck.read_bytes()) != version:
                raise SlideChanged(deck.name)

        write_atomically(deck, publish)
        history.version = _digest(new)
        _remember(key, history)
        return {"version": history.version, "undo": bool(history.undo), "redo": bool(history.redo)}
