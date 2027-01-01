"""A built deck as the Slides panel shows it (decision 0016): its slides in order, each one a
self-contained SVG the panel draws as an image (a section is drawn by `section_view`).

The slides come from the pages folder whose last build wrote the deck. What PowerPoint would show
beyond the page (notes, transition, background, the native charts and tables) is read from the
built .pptx, so the panel shows what the user will get.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import mimetypes
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx.compiler import EMU_PER_PX, SVG_NS
from coscribe_pptx.icons import expand_icons
from coscribe_pptx.manifest import slide_digest
from coscribe_pptx.native import native_kind
from coscribe_pptx.section_format import PAGE_SIZES, TEMPLATE_SIZES
from coscribe_pptx.slide_drawing import source_drawing
from coscribe_pptx.template import canvas
from coscribe_pptx.text_box import EMU_PER_PX as SECTION_EMU_PER_PX
from lxml import etree
from pptx import Presentation

from ...._file_locks import file_lock
from ...._presentation_record import MANIFEST, read_manifest
from ...._presentation_record import pages_folder as pages_folder
from . import file_order, retained_png
from .build import DeckChangedError, _source_hash, matches_build
from .history import COMMENTS, actions, read_log, slide_id
from .panel_revision import deck_version
from .section_view import draw_text_boxes, section_drawing
from .view_native import native_drawings
from .view_template import effective_background, template_shapes, underlay

_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_XLINK = "{http://www.w3.org/1999/xlink}href"
# Elements that could fetch or run something if the SVG were ever opened as a document; an
# image never runs them, but the route serves the SVG on the app's own origin.
_UNSAFE = {"script", "foreignObject", "iframe", "object", "embed"}
_SHAPES = {"sp", "pic", "graphicFrame", "grpSp", "cxnSp"}
# A comment's anchor names its element by the start of its words; past this it stops being a name.
_SNIPPET = 32
_IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml"}


# An affine map, as SVG's matrix(a b c d e f).
_Place = tuple[float, float, float, float, float, float]
_SAME_PLACE: _Place = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


class NotBuiltFromPages(ValueError):
    """The .pptx was not written by a build of a pages folder next to it."""


def page_version(base: str, identity: str) -> str:
    """The card round-trips both values in its existing opaque version field."""
    # A page edit carries no comments. It snapshots the latest ones under lock.
    # History and arrangement can replace them, so they still require the full base.
    return f"{base[:64]}.{identity}"


def read_deck(deck: Path, resource_root: Path | None = None) -> dict[str, Any]:
    """The deck's slides for the panel. `changed` says the .pptx or a page differs from what the
    last build saw, so what the panel shows may not be what the file holds."""
    with file_lock(deck):
        folder = pages_folder(deck)
        if folder is None:
            raise NotBuiltFromPages(f"{deck.name} was not built from pages")
        with file_lock(folder / COMMENTS):
            return _read_deck(deck, folder, resource_root)


def page_size(prs: Any, *, template: bool = False) -> str | None:
    """Only non-default section sizes need an explicit marker."""
    size = canvas(prs)
    sizes = TEMPLATE_SIZES if template else PAGE_SIZES
    return next((key for key, page in sizes.items() if page == size), None)


def _read_deck(deck: Path, folder: Path, resource_root: Path | None) -> dict[str, Any]:
    from .import_preview import draft_pages

    manifest = read_manifest(folder / MANIFEST)
    entries = manifest["pages"]
    log = read_log(folder)
    pages = [folder / entry["page"] for entry in entries]
    version = deck_version(deck, folder, pages, log)
    prs = Presentation(str(deck))
    size = page_size(prs, template=bool(manifest.get("template")))
    changed = not matches_build(deck, folder, displayed=manifest)
    slides: list[dict[str, Any]] = []
    fingerprints = draft_pages(deck) if resource_root is not None and not changed else ()
    shared: dict[Any, str] = {}
    positions = file_order.sources(prs, manifest, deck) if changed else list(range(len(entries)))
    for index, source in enumerate(positions):
        slide = file_order.slide_at(prs, index)
        entry = entries[source] if source is not None else {}
        page = folder / entry.get("page", f"PowerPoint-{slide.slide_id}")
        text = page.read_text(encoding="utf-8") if entry and page.is_file() else None
        source_matches = text is not None and _source_hash(text) == entry["source"]
        if not source_matches:
            changed = True
        identity = slide_id(manifest, page.stem)
        picture = None
        if text is not None and resource_root is not None:
            inputs = _picture_inputs(text, page, resource_root)
            if inputs is not None:
                try:
                    picture = _picture_revision(
                        prs, slide, index, manifest, entry, page, text, inputs, shared
                    )
                except (AttributeError, KeyError, OSError, ValueError):
                    # A picture identity is only an optimization. Keep the readable preview.
                    pass
        fingerprint = _draft_fingerprint(manifest, len(slides), identity, picture, fingerprints)
        slides.append(
            {
                "name": page.name,
                "drawingMatchesPage": source_matches
                and bool(entry.get("drawing"))
                and entry["drawing"] == source_drawing(slide, entry),
                **({"draftFingerprint": fingerprint} if fingerprint else {}),
                **({"pageSize": size} if size else {}),
                "slide_id": identity,
                "version": page_version(version, identity) if text is not None else None,
                **({"pictureRevision": picture} if resource_root is not None else {}),
                "kind": "section" if page.suffix.lower() == ".html" else "page",
                "notes": _notes(slide),
                "transition": _transition(slide),
                "background": _background(slide),
                "effective_background": effective_background(slide),
                "elements": slide_elements(slide, prs.slide_width or 1, prs.slide_height or 1),
            }
        )
    return {
        "title": deck.stem,
        "folder": folder.name,
        "changed": changed,
        "slides": slides,
        "history": actions(log),
        "version": None if changed else version,
    }


def _draft_fingerprint(
    manifest: dict[str, Any], index: int, identity: str, picture: str | None, pages: tuple[str, ...]
) -> str | None:
    if not picture or not identity or index >= len(pages):
        return None
    page = manifest["pages"][index]["page"]
    basis = [identity, page, picture, pages[index], manifest.get("template")]
    return hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()


def _picture_inputs(text: str, page: Path, resource_root: Path) -> dict[str, str] | None:
    """Capture exactly the authorized external image bytes, not the last build's record.

    Missing pictures may be recovered using the whole package/manifest: no reusable identity
    in that case. Section pictures retain their source hrefs when converted to SVG.
    """
    try:
        root = ET.fromstring(text)
        _make_safe(root)
        inputs: dict[str, str] = {}
        section = page.suffix.lower() != ".svg"
        for node in root.iter():
            tag = node.tag.rsplit("}", 1)[-1]
            if section and tag == "img":
                href = node.get("src", "")
            elif tag == "image" and (section or node.tag == f"{{{SVG_NS}}}image"):
                href = node.get("href", node.get(_XLINK, ""))
            else:
                continue
            if href.startswith("data:") or href in inputs:
                continue
            uri = _image_uri(href, page.parent, resource_root.resolve())
            if uri is None:
                return None
            inputs[href] = uri
        return inputs
    except (OSError, ET.ParseError, ValueError, RuntimeError):
        return None


def _picture_revision(
    prs: Any,
    slide: Any,
    index: int,
    manifest: dict[str, Any],
    entry: dict[str, Any],
    page: Path,
    text: str,
    inputs: dict[str, str],
    shared: dict[Any, str],
) -> str:
    # slide_svg reads the slide's native charts/tables, its layout/master underlay and the
    # latter's theme/pictures. Their direct relationship blobs cover those reads; slide
    # dimensions and the manifest's template shape count are separate drawing inputs.
    def common(part_owner: Any) -> str:
        if part_owner.part not in shared:
            shared[part_owner.part] = slide_digest(part_owner)
        return shared[part_owner.part]

    layout = slide.slide_layout
    # The native presentation's default text styles are shared across slides. Conservatively
    # invalidate on their change even where the source-page renderer has its own font defaults.
    defaults = prs.element.find(f"{_P}defaultTextStyle")
    style = hashlib.sha256(etree.tostring(defaults)).hexdigest() if defaults is not None else ""
    # Identical drawings can be different slides, or use a new relationship.
    ref = prs._element.sldIdLst[index]
    dependencies = [
        (ref.id, ref.rId, str(slide.part.partname)),
        page.suffix.lower(),
        prs.slide_width,
        prs.slide_height,
        style,
        bool(manifest.get("template")),
        entry.get("template_shapes", 0),
        slide_digest(slide),
        common(layout),
        common(layout.slide_master),
        sorted((href, hashlib.sha256(uri.encode()).hexdigest()) for href, uri in inputs.items()),
    ]
    return hashlib.sha256(text.encode() + b"\0" + json.dumps(dependencies).encode()).hexdigest()


def slide_svg(
    deck: Path, index: int, resource_root: Path | None, picture_revision: str | None = None
) -> str:
    """Slide `index` (from 0) as one SVG with nothing outside it: icons drawn, pictures inlined,
    native charts and tables drawn from the built deck. With `resource_root` None the pictures
    keep their hrefs, for a renderer that reads them from the pages folder itself. Raises
    IndexError for no such slide, NotBuiltFromPages, and SectionError for a section that cannot
    be read."""
    folder = pages_folder(deck)
    if folder is None:
        raise NotBuiltFromPages(f"{deck.name} was not built from pages")
    manifest = read_manifest(folder / MANIFEST)
    entries = manifest["pages"]
    prs = Presentation(str(deck))
    source = file_order.source_index(prs, manifest, index, deck)
    page = folder / entries[source]["page"]
    slide = file_order.slide_at(prs, index)
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    text = page.read_text(encoding="utf-8")
    section = page.suffix.lower() != ".svg"
    inputs = None
    if picture_revision is not None:
        inputs = _picture_inputs(text, page, resource_root) if resource_root is not None else None
        actual = None
        if inputs is not None:
            try:
                actual = _picture_revision(
                    prs, slide, index, manifest, entries[source], page, text, inputs, {}
                )
            except (AttributeError, KeyError, OSError, ValueError):
                pass
        if actual != picture_revision:
            raise DeckChangedError("The slide picture changed before it could be drawn.")
    root = (
        section_drawing(
            text,
            page_size=page_size(prs, template=bool(manifest.get("template"))),
            template=bool(manifest.get("template")),
        )
        if section
        else ET.fromstring(text)
    )
    if not section:
        draw_text_boxes(root)
    _make_safe(root)
    expand_icons(root)
    if resource_root is not None:
        _inline_images(
            root,
            page.parent,
            resource_root.resolve(),
            lambda href: retained_png.recover(
                deck, manifest, index, page, page.parent, resource_root, href
            ),
            inputs=inputs,
        )
    scale = SECTION_EMU_PER_PX if section else EMU_PER_PX
    copied = template_shapes(slide, entries[source].get("template_shapes", 0))
    _draw_natives(root, slide, scale, copied)
    beneath = underlay(slide, copied, scale)
    if beneath:
        root.insert(0, ET.fromstring(f'<g xmlns="{SVG_NS}">{beneath}</g>'))
    return ET.tostring(root, encoding="unicode")


def slide_elements(slide: Any, width: int, height: int) -> list[dict[str, Any]]:
    """What a comment can be put on: every shape, inside groups too, with its box as fractions of
    the slide and a label that names it ("Title", 'Text "Q3 at a glance"', "Chart")."""
    found: list[dict[str, Any]] = []
    _collect(slide.shapes._spTree, _SAME_PLACE, width, height, found)
    return found


def _collect(tree: Any, place: _Place, width: int, height: int, found: list[Any]) -> None:
    """`place` maps the tree's child coordinates, in EMU, to the slide."""
    for el in tree:
        tag = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""
        if tag not in _SHAPES:
            continue
        xfrm = el.find(f"{_P}grpSpPr/{_A}xfrm") if tag == "grpSp" else _xfrm(el)
        rect = _rect(xfrm) if xfrm is not None else None
        if rect is None:
            continue
        x, y, w, h = rect
        turned = _then(_turn(xfrm, rect), place)
        if tag == "grpSp":
            child = _rect(xfrm, "chOff", "chExt")
            if child is None:
                continue
            cx, cy, cw, ch = child
            sx, sy = w / (cw or 1), h / (ch or 1)
            inside = _then((sx, 0.0, 0.0, sy, x - cx * sx, y - cy * sy), turned)
            _collect(el, inside, width, height, found)
            continue
        cnv = el.find(f".//{_P}cNvPr")
        corners = [_at(turned, a, b) for a in (x, x + w) for b in (y, y + h)]
        (left, top), (right, bottom) = (
            [pick(axis) for axis in zip(*corners, strict=True)] for pick in (min, max)
        )
        found.append(
            {
                "id": cnv.get("id") if cnv is not None else "",
                "label": _label(el, tag),
                "box": [
                    left / width,
                    top / height,
                    (right - left) / width,
                    (bottom - top) / height,
                ],
            }
        )


def _at(place: _Place, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = place
    return a * x + c * y + e, b * x + d * y + f


def _then(first: _Place, second: _Place) -> _Place:
    a, b, c, d, e, f = first
    p, q, r, s, _e, _f = second
    x, y = _at(second, e, f)
    return a * p + b * r, a * q + b * s, c * p + d * r, c * q + d * s, x, y


def _turn(xfrm: Any, rect: tuple[float, float, float, float]) -> _Place:
    """The flips and the rotation of a shape or group, about the middle of its box."""
    x, y, w, h = rect
    turn = math.radians(int(xfrm.get("rot", 0)) / 60000)
    flip_x, flip_y = (-1 if xfrm.get(n) in ("1", "true") else 1 for n in ("flipH", "flipV"))
    a, b = math.cos(turn) * flip_x, math.sin(turn) * flip_x
    c, d = -math.sin(turn) * flip_y, math.cos(turn) * flip_y
    mx, my = x + w / 2, y + h / 2
    return a, b, c, d, mx - a * mx - c * my, my - b * mx - d * my


def _xfrm(el: Any) -> Any:
    found = el.find(f"{_P}spPr/{_A}xfrm")
    if found is None:
        found = el.find(f"{_P}xfrm")
    return found


def _rect(
    xfrm: Any, place: str = "off", size: str = "ext"
) -> tuple[float, float, float, float] | None:
    """None where the shape leaves its position or its size to the layout."""
    off, ext = xfrm.find(f"{_A}{place}"), xfrm.find(f"{_A}{size}")
    if off is None or ext is None:
        return None
    return (
        float(off.get("x", 0)),
        float(off.get("y", 0)),
        float(ext.get("cx", 0)),
        float(ext.get("cy", 0)),
    )


def _label(el: Any, tag: str) -> str:
    if tag == "pic":
        return "Picture"
    if tag == "cxnSp":
        return "Line"
    if tag == "graphicFrame":
        uri = el.find(f".//{_A}graphicData")
        kind = (uri.get("uri", "") if uri is not None else "").rsplit("/", 1)[-1]
        return {"chart": "Chart", "table": "Table"}.get(kind, "Object")
    words = " ".join("".join(t.text or "" for t in p.iter(f"{_A}t")) for p in el.iter(f"{_A}p"))
    words = " ".join(words.split())
    if el.find(f".//{_P}ph[@type='title']") is not None:
        return f'Title "{_snippet(words)}"' if words else "Title"
    return f'Text "{_snippet(words)}"' if words else "Shape"


def _snippet(words: str) -> str:
    return words if len(words) <= _SNIPPET else words[: _SNIPPET - 1] + "…"


def _make_safe(root: ET.Element) -> None:
    for parent in list(root.iter()):
        for child in list(parent):
            if not isinstance(child.tag, str):
                continue
            if child.tag.rsplit("}", 1)[-1] in _UNSAFE:
                parent.remove(child)
                continue
            for name in [n for n in child.attrib if n.lower().startswith("on")]:
                del child.attrib[name]
    for name in [n for n in root.attrib if n.lower().startswith("on")]:
        del root.attrib[name]


def _inline_images(
    root: ET.Element,
    folder: Path,
    resource_root: Path,
    fallback: Callable[[str], bytes | None] | None = None,
    *,
    inputs: dict[str, str] | None = None,
) -> None:
    """A picture becomes a data URI: an SVG drawn as an image loads nothing from outside it."""
    for image in root.iter(f"{{{SVG_NS}}}image"):
        key = "href" if "href" in image.attrib else _XLINK
        href = image.get(key, "")
        if href.startswith("data:"):
            continue
        if inputs is None:
            data = _image_uri(href, folder, resource_root)
        elif href not in inputs:
            # Never bind a revision to a picture the captured dependencies did not cover.
            raise DeckChangedError("The slide picture inputs could not be matched.")
        else:
            data = inputs[href]
        if data is None and fallback and (picture := fallback(href)):
            data = f"data:image/png;base64,{base64.b64encode(picture).decode()}"
        image.attrib.pop("href", None)
        image.attrib.pop(_XLINK, None)
        if data:
            image.set("href", data)


def _image_uri(href: str, folder: Path, resource_root: Path) -> str | None:
    if not href or re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I):
        return None
    path = (folder / href).resolve()
    kind = mimetypes.guess_type(path.name)[0]
    if kind not in _IMAGE_TYPES or not path.is_file() or not path.is_relative_to(resource_root):
        return None
    return f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _draw_natives(root: ET.Element, slide: Any, emu_per_px: float, copied: list[Any]) -> None:
    font = root.get("font-family", "Microsoft YaHei, Arial")
    groups = [g for g in root.iter(f"{{{SVG_NS}}}g") if native_kind(g)]
    # A table the slide took over from a template slide has no group on the page; the underlay
    # draws it.
    drawings = native_drawings(slide, emu_per_px, font, skip=copied)
    for group, markup in zip(groups, drawings, strict=False):
        for child in list(group):
            group.remove(child)
        for attr in [a for a in group.attrib if a != "id"]:
            del group.attrib[attr]
        if markup:
            group.append(ET.fromstring(f'<g xmlns="{SVG_NS}">{markup}</g>'))


def _notes(slide: Any) -> str:
    if not slide.has_notes_slide:
        return ""
    frame = slide.notes_slide.notes_text_frame
    # A notes page can hold only the slide's picture and a page number.
    return str(frame.text or "") if frame is not None else ""


def _transition(slide: Any) -> str | None:
    """PowerPoint's name for the slide's transition, None without one. Morph sits in an
    mc:AlternateContent, so it is found anywhere in the slide's top level."""
    for element in slide._element.iter(f"{_P}transition", "{*}transition"):
        kinds = [c.tag.rsplit("}", 1)[-1] for c in element if isinstance(c.tag, str)]
        kinds = [k for k in kinds if k not in {"sndAc", "extLst"}]
        if kinds:
            return kinds[0]
    return None


def _background(slide: Any) -> str | None:
    fill = slide._element.find(f"{_P}cSld/{_P}bg/{_P}bgPr/{_A}solidFill/{_A}srgbClr")
    return f"#{fill.get('val')}" if fill is not None else None
