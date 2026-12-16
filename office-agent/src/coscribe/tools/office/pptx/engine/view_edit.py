"""The Slides panel's edits (design §3, decision 0016): a slide read as the parts the editor
places, and a slide written back as a section, after which the deck is built again.

An SVG page is read as the section it converts to and becomes that section only when the edit is
saved, so opening a slide to look at it changes nothing. A save is refused when the slide's file
changed since it was read (coscribe wrote it meanwhile), or when the .pptx was changed outside
coscribe, whose changes a build from the pages would throw away.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from coscribe_pptx.compiler import SVG_NS
from coscribe_pptx.icons import expand_icons
from coscribe_pptx.section_format import TEMPLATE_SIZES, SectionError, TemplateEdit, parse_section
from coscribe_pptx.text_box import EMU_PER_PX
from PIL import Image
from pptx import Presentation

from ...._file_locks import file_lock, write_atomically
from ...._presentation_record import MANIFEST, read_manifest
from . import object_ids
from .build import _refuse_if_changed, build_deck, page_files
from .history import read_log, record_state, slide_id
from .panel_revision import deck_version, revision
from .section_view import Part, section_drawing
from .svg_to_section import convert_page
from .view import (
    NotBuiltFromPages,
    _draw_natives,
    _inline_images,
    _make_safe,
    page_size,
    page_version,
    pages_folder,
)
from .view_template import template_shapes, underlay

_ASSET_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "GIF": ".gif", "WEBP": ".webp"}
_LEGACY_RASTERS = {"BMP", "TIFF"}
MAX_ASSET_BYTES = 15 * 1024 * 1024
# Room around an element's own box in its picture: strokes, a chart's labels and an icon's
# lines are drawn a little past the box and would be cut off at it.
MARGIN = 24
_MAX_SOURCE = 400_000


class SlideChanged(Exception):
    """The slide's file is not the one the edit started from."""


def slide_parts(
    deck: Path, index: int, resource_root: Path, *, bind_objects: bool = False
) -> dict[str, Any]:
    """Slide `index` (from 0) for the editor: its section source, the version a save must name,
    and per element of the section, in document order with a container before what it holds, its
    box (canvas px, where the layout put it) and, for all but text, a picture of it alone (an SVG
    data URI covering the box plus `MARGIN`). Text is drawn by the editor itself, which lines its
    first baseline up with the slide's picture: `baseline` is where that picture puts it (canvas
    px from the top of the slide), or null for text with no line."""
    with file_lock(deck):
        return _slide_parts(deck, index, resource_root, bind_objects)


def _editor_source(page: Path, resource_root: Path, template: bool) -> str:
    source = page.read_text(encoding="utf-8")
    if page.suffix.lower() == ".svg":
        source, _ = convert_page(
            source, svg_dir=page.parent, resource_root=resource_root, template=template
        )
    return source


def _slide_parts(deck: Path, index: int, resource_root: Path, bind_objects: bool) -> dict[str, Any]:
    page, base, identity, manifest = _page(deck, index)
    folder = page.parent
    prs = Presentation(str(deck))
    template = bool(manifest.get("template"))
    source = _editor_source(page, resource_root, template)
    if bind_objects:
        source, ids = object_ids.identify(source, identity)
    if page.suffix.lower() != ".svg" and (size := page_size(prs, template=template)):
        if not parse_section(source).page_size:
            root = ET.fromstring(source)
            root.set("data-page-size", size)
            source = ET.tostring(root, encoding="unicode")
    ET.register_namespace("", SVG_NS)
    found: list[Part] = []
    root = section_drawing(source, found)
    _make_safe(root)
    expand_icons(root)
    _inline_images(root, folder, resource_root.resolve())
    slides = prs.slides
    backdrop = None
    if index < len(slides):
        copied = template_shapes(slides[index], manifest["pages"][index].get("template_shapes", 0))
        _draw_natives(root, slides[index], EMU_PER_PX, copied)
        if template:
            layer = underlay(slides[index], copied, EMU_PER_PX)
            svg = f'<svg xmlns="{SVG_NS}" viewBox="{root.attrib["viewBox"]}">{layer}</svg>'
            backdrop = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    defs = [child for child in root if child.tag == f"{{{SVG_NS}}}defs"]
    section = parse_section(source)
    parts = []
    for position, node in enumerate(section.nodes):
        part = found[node.index] if node.index is not None else None
        box = list(node.box) if node.box is not None else None
        picture = None
        if part is not None and part.kind == "drawing" and box is not None:
            picture = _picture(box, root.get("font-family", ""), defs, part.drawn)
        kind = part.kind if part else "stack"
        entry: dict[str, Any] = {"kind": kind, "box": box, "picture": picture}
        if part is not None and part.kind == "text":
            entry["baseline"] = _first_baseline(part.drawn)
        # A container with no card of its own draws nothing.
        if bind_objects:
            if kind == "refused":
                raise object_ids.UnsupportedObject()
            entry["object_id"] = ids[position]
        parts.append(entry)
    return {
        "name": page.name,
        "kind": "section" if page.suffix.lower() == ".html" else "page",
        "slide_id": identity,
        "version": page_version(base, identity),
        "source": source,
        "parts": parts,
        **({"underlay": backdrop} if backdrop else {}),
    }


def save_slide(
    deck: Path,
    index: int,
    *,
    source: str,
    version: str,
    resource_root: Path,
    removed_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Write `source` as slide `index`'s section and build the deck again. Raises SectionError
    for a section the language refuses, SlideChanged and DeckChangedError as the module says.
    Returns the slide's new file name and version, and the build's errors on it (text that no
    longer fits its box, ...): its advice to the model on style is not for the user."""
    if len(source) > _MAX_SOURCE:
        raise SectionError("the slide is too large")
    section = parse_section(source)
    with file_lock(deck):
        page, base, identity, manifest = _page(deck, index, version)
        folder = page.parent
        if manifest.get("template") or section.template_binding:
            old = ET.fromstring(page.read_bytes())
            if any(
                old.get(k) != section.template_binding.get(k)
                for k in ("data-template-slide", "data-layout")
            ):
                raise TemplateEdit("an edit cannot change the template binding")
        # The card edits named objects. Internal importers may still replace a whole section.
        if removed_ids is not None:
            _, ids = object_ids.identify(
                _editor_source(page, resource_root, bool(manifest.get("template"))), identity
            )
            if not object_ids.matches(source, ids, removed_ids):
                raise SlideChanged(page.name)
        with revision(deck, folder, base, template_pages=True) as (work, candidate):
            expected = page_size(Presentation(str(deck)), template=bool(manifest.get("template")))
            if section.page_size != TEMPLATE_SIZES.get(expected or ""):
                raise SectionError("an edit cannot change the deck size")
            # The pages as they are before the change, so it can be undone even when no build was
            # recorded since they were written.
            record_state(work, page_files(work, (".svg", ".html")), "coscribe")
            page = work / page.name
            target = page.with_suffix(".html")
            write_atomically(target, lambda tmp: tmp.write_text(source, encoding="utf-8"))
            if page != target:
                page.unlink()
            report = build_deck(
                work, candidate, panel_assets=folder, resource_root=resource_root, recorded_as="you"
            )
        _, saved_base, identity, _ = _page(deck, index)
    built = next((p for p in report.pages if p.name == target.name), None)
    return {
        "name": target.name,
        "version": page_version(saved_base, identity),
        "problems": built.errors if built else [],
    }


def validated_picture(data: bytes, *, native: bool = False) -> dict[str, Any]:
    """The same content identity and intrinsic size for every insertion path."""
    if not data or len(data) > MAX_ASSET_BYTES:
        raise ValueError("invalid picture size")
    try:
        with Image.open(io.BytesIO(data)) as image:
            kind, (width, height) = image.format, image.size
            if (kind not in _ASSET_FORMATS and kind not in _LEGACY_RASTERS) or (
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


def add_slide_asset(
    deck: Path, name: str, data: bytes, *, index: int, version: str
) -> dict[str, Any]:
    """Reserve a new name only for the slide revision that requested the upload."""
    picture = validated_picture(data)
    if picture["format"] in _LEGACY_RASTERS:
        # Keep native PPTX bytes intact. Page assets must also render in the browser.
        png = io.BytesIO()
        with Image.open(io.BytesIO(data)) as image:
            image.convert("RGBA").save(png, format="PNG")
        data = png.getvalue()
        picture = validated_picture(data)
    with file_lock(deck):
        page, _, _, _ = _page(deck, index, version)
        return _store_asset(page.parent, name, data, picture)


def _store_asset(folder: Path, name: str, data: bytes, record: dict[str, Any]) -> dict[str, Any]:
    kind = record["format"]
    assets = folder / "assets"
    if assets.resolve() != folder.resolve() / "assets":
        raise ValueError("invalid asset directory")
    assets.mkdir(exist_ok=True)
    stem = re.sub(r"[^\w-]+", "-", Path(name).stem).strip("-")[:60] or "picture"
    # Another upload can claim a free name before the first byte is written.
    n = 1
    while True:
        name = stem if n == 1 else f"{stem}-{n}"
        target = assets / f"{name}{_ASSET_FORMATS[kind]}"
        try:
            with target.open("xb") as picture:
                picture.write(data)
            break
        except FileExistsError:
            n += 1
    return {"src": f"assets/{target.name}", **record}


def _page(
    deck: Path, index: int, expected: str | None = None
) -> tuple[Path, str, str, dict[str, Any]]:
    folder = pages_folder(deck)
    if folder is None:
        raise NotBuiltFromPages(f"{deck.name} was not built from pages")
    record = read_manifest(folder / MANIFEST)
    if record.get("template") and not isinstance(record["template"], dict):
        raise TemplateEdit("template")
    pages = [folder / entry["page"] for entry in record["pages"]]
    base = deck_version(deck, folder, pages, read_log(folder))
    if not 0 <= index < len(pages):
        # A fresh request for a nonexistent index is still a 404. A stale selection
        # can disappear after a deletion, which is an edit conflict instead.
        if expected is not None and expected.partition(".")[0] != base[:64]:
            raise SlideChanged(deck.name)
        raise IndexError(f"no slide {index + 1}")
    page = pages[index]
    identity = slide_id(record, page.stem)
    if expected is not None and page_version(base, identity) != expected:
        # Keep the more specific warning for changes made in PowerPoint.
        _refuse_if_changed(deck, record, folder)
        raise SlideChanged(page.name)
    return page, base, identity, record


def _first_baseline(drawn: list[ET.Element]) -> float | None:
    for elem in drawn:
        line = next(elem.iter(f"{{{SVG_NS}}}text"), None)
        if line is not None and line.get("y"):
            return float(line.get("y", "0"))
    return None


def _picture(box: list[float], font: str, defs: list[ET.Element], drawn: list[ET.Element]) -> str:
    x, y, width, height = box
    svg = ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "viewBox": f"{x - MARGIN:g} {y - MARGIN:g} {width + 2 * MARGIN:g} "
            f"{height + 2 * MARGIN:g}",
            "width": f"{width + 2 * MARGIN:g}",
            "height": f"{height + 2 * MARGIN:g}",
            "font-family": font,
        },
    )
    svg.extend(copy.deepcopy(d) for d in defs)
    svg.extend(copy.deepcopy(d) for d in drawn if d.tag != f"{{{SVG_NS}}}defs")
    data = ET.tostring(svg, encoding="unicode").encode("utf-8")
    return "data:image/svg+xml;base64," + base64.b64encode(data).decode()
