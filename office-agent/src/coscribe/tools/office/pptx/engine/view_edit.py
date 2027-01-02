"""The Slides panel's edits (design §3, decision 0016): a slide read as the parts the editor
places, and a slide written back as a section, after which the deck is built again.

An SVG page is read as the section it converts to and becomes that section only when the edit is
saved. Grouped icon actions and reversible text edits retain the SVG and its source keys.
A save is refused when the slide's file
changed since it was read (coscribe wrote it meanwhile), or when the .pptx was changed outside
coscribe, whose changes a build from the pages would throw away.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, NotRequired, TypedDict
from xml.etree import ElementTree as ET

from coscribe_ooxml import upright_picture
from coscribe_pptx import MAX_ASSET_BYTES as MAX_ASSET_BYTES
from coscribe_pptx import PageProjection, convert_page, edit_page_icon, inspect_page
from coscribe_pptx import validated_picture as validated_picture
from coscribe_pptx.compiler import SVG_NS
from coscribe_pptx.editing import ASSET_FORMATS as _ASSET_FORMATS
from coscribe_pptx.editing import LEGACY_RASTERS as _LEGACY_RASTERS
from coscribe_pptx.icons import expand_icons
from coscribe_pptx.section_format import (
    TEMPLATE_SIZES,
    Section,
    SectionError,
    TemplateEdit,
    UnsafeRebuild,
    parse_section,
)
from coscribe_pptx.text_box import EMU_PER_PX
from PIL import Image
from pptx import Presentation

from ...._file_locks import file_lock, write_atomically
from ...._presentation_record import MANIFEST, read_manifest
from . import file_order, local_edit, object_ids, retained_png, svg_text
from .build import (
    _panel_template,
    _refuse_if_changed,
    _source_hash,
    build_deck,
    matches_build,
    page_files,
)
from .history import read_log, record_state, remember_archive, slide_id
from .panel_check import PanelCheck
from .panel_revision import deck_version
from .panel_revision import revision as panel_revision
from .section_view import Part, section_drawing
from .svg_objects import has_mixed_formats
from .view import (
    NotBuiltFromPages,
    _draft_fingerprint,
    _draw_natives,
    _inline_images,
    _make_safe,
    _picture_inputs,
    _picture_revision,
    page_size,
    page_version,
    pages_folder,
)
from .view_template import template_shapes, underlay

if TYPE_CHECKING:
    from ..edit_commit import DeckEdit

# Room around an element's own box in its picture: strokes, a chart's labels and an icon's
# lines are drawn a little past the box and would be cut off at it.
MARGIN = 24
_MAX_SOURCE = 400_000


class SlideChanged(Exception):
    """The slide's file is not the one the edit started from."""


def slide_parts(
    deck: Path,
    index: int,
    resource_root: Path,
    *,
    bind_objects: bool = False,
    include_selection: bool = False,
) -> dict[str, Any]:
    """Slide `index` (from 0) for the editor: its section source, the version a save must name,
    and per element of the section, in document order with a container before what it holds, its
    box (canvas px, where the layout put it) and, for all but text, a picture of it alone (an SVG
    data URI covering the box plus `MARGIN`). Text is drawn by the editor itself, which lines its
    first baseline up with the slide's picture: `baseline` is where that picture puts it (canvas
    px from the top of the slide), or null for text with no line; `nudge`, for a converted page's
    text, is how far right of its box that picture starts it."""
    with file_lock(deck):
        return _slide_parts(deck, index, resource_root, bind_objects, include_selection)


def _editor_source(
    page: Path, resource_root: Path, template: bool, source: str | None = None
) -> str:
    if source is None:
        source = page.read_text(encoding="utf-8")
    if page.suffix.lower() == ".svg":
        source, _ = convert_page(
            source, svg_dir=page.parent, resource_root=resource_root, template=template
        )
    return source


def _editor_read(
    deck: Path,
    page: Path,
    index: int,
    identity: str,
    manifest: dict[str, Any],
    resource_root: Path,
    include_selection: bool,
) -> tuple[Any, str, PageProjection | None, dict[str, str] | None, str | None]:
    from .import_preview import draft_pages

    folder = page.parent
    package = deck.read_bytes()
    prs = Presentation(io.BytesIO(package))
    authored = page.read_text(encoding="utf-8")
    template = bool(manifest.get("template"))
    projection = None
    if include_selection and page.suffix.lower() == ".svg":
        try:
            projection = inspect_page(
                authored,
                slide_key=identity,
                svg_dir=folder,
                resource_root=resource_root,
                template=template,
            )
        except (ValueError, SyntaxError):
            # An ambiguous source can still support the existing whole-section editor.
            pass
    source = (
        projection.section
        if projection
        else _editor_source(page, resource_root, template, authored)
    )
    # Use the very same authorized bytes for the drawing and the draft. A linked SVG
    # may have already consumed an image during conversion, before it reached this step.
    inputs = _picture_inputs(authored, page, resource_root)
    if page.suffix.lower() == ".svg" and inputs:
        inputs = None
    fingerprint = None
    if (
        inputs is not None
        and index < len(manifest["pages"])
        and manifest["pages"][index]["page"] == page.name
        and (refs := prs._element.sldIdLst) is not None
        and index < len(refs)
    ):
        entry = manifest["pages"][index]
        try:
            picture = _picture_revision(
                prs,
                file_order.slide_at(prs, index),
                index,
                manifest,
                entry,
                page,
                authored,
                inputs,
                {},
            )
            fingerprint = _draft_fingerprint(
                manifest, index, identity, picture, draft_pages(io.BytesIO(package))
            )
        except (AttributeError, KeyError, OSError, ValueError):
            # Keep the editable parts even if recovery cannot be proved.
            pass
    return prs, source, projection, inputs, fingerprint


def _draft_fields(inputs: dict[str, str] | None, fingerprint: str | None) -> dict[str, str]:
    if inputs is None or not fingerprint:
        return {}
    pictures = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    return {"draftFingerprint": fingerprint, "draftPictures": pictures}


def _saved_draft(
    deck: Path, index: int, root: Path, page: Path, identity: str, manifest: dict[str, Any]
) -> dict[str, str]:
    # Still under the publication lock. A missing optional proof must not turn a
    # completed save into a reported failure.
    try:
        _, _, _, inputs, fingerprint = _editor_read(
            deck, page, index, identity, manifest, root, False
        )
        return _draft_fields(inputs, fingerprint)
    except (AttributeError, KeyError, OSError, ValueError, SyntaxError, RuntimeError):
        return {}


def _slide_parts(
    deck: Path, index: int, resource_root: Path, bind_objects: bool, include_selection: bool
) -> dict[str, Any]:
    page, base, identity, manifest = _page(deck, index)
    folder = page.parent
    template = bool(manifest.get("template"))
    prs, source, projection, inputs, fingerprint = _editor_read(
        deck, page, index, identity, manifest, resource_root, include_selection
    )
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
    _inline_images(
        root,
        folder,
        resource_root.resolve(),
        lambda href: retained_png.recover(deck, manifest, index, page, folder, resource_root, href),
        inputs=inputs,
    )
    slides = prs.slides
    backdrop = None
    if index < len(slides):
        page_entry = next(e for e in manifest["pages"] if e["page"] == page.name)
        copied = template_shapes(slides[index], page_entry.get("template_shapes", 0))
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
            lines = [line for group in part.drawn for line in group.iter(f"{{{SVG_NS}}}text")]
            entry["baseline"] = (
                float(lines[0].get("y", "0")) if lines and lines[0].get("y") else None
            )
            if part.nudge:
                entry["nudge"] = round(part.nudge, 2)
            if len(lines) > 1:
                entry["previewLines"] = ["".join(line.itertext()) for line in lines]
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
        **_draft_fields(inputs, fingerprint),
        "source": source,
        "parts": parts,
        **(
            {
                "selection": {
                    "revision": projection.revision,
                    "width": projection.width,
                    "height": projection.height,
                    "tree": [asdict(node) for node in projection.tree],
                }
            }
            if projection
            else {}
        ),
        **({"underlay": backdrop} if backdrop else {}),
    }


class IconChange(TypedDict):
    revision: str
    key: str
    action: str
    x: NotRequired[float | None]
    y: NotRequired[float | None]
    color: NotRequired[str | None]


def _stage_page(
    work: Path,
    deck: Path,
    page: Path,
    check: PanelCheck,
    index: int,
    original: str,
    source: str,
    svg: str | None,
) -> Path:
    # The pages as they are before the change, so it can be undone even when no build was
    # recorded since they were written.
    record_state(work, page_files(work, (".svg", ".html")), "coscribe")
    page = work / page.name
    # A template can carry linked artwork into a section. Undo still restores
    # the original generated SVG and its exact PowerPoint archive.
    if svg is not None or (page.suffix.lower() == ".svg" and check.template_shapes):
        remember_archive(work, deck)
    target = page if svg is not None else page.with_suffix(".html")
    write_atomically(target, lambda tmp: tmp.write_text(svg or source, encoding="utf-8"))
    if page != target:
        page.unlink()
    if not check.requested and source != original:
        check.requested.append(f"edit slide {index + 1}")
    if page != target:
        if not check.requested:
            check.requested.append(f"convert slide {index + 1} from SVG")
        limit = f"Visual fidelity of slide {index + 1} after SVG conversion"
        mixed = has_mixed_formats(original, source)
        check.unverified.append(f"{limit} for text with mixed formats" if mixed else limit)
    return target


def _bind_projection(
    page: Path,
    identity: str,
    manifest: dict[str, Any],
    check: PanelCheck,
    index: int,
    original: str,
    source: str,
    section: Section,
    resource_root: Path,
    candidate: Path,
    picture_edit: DeckEdit | None,
    *,
    removed_ids: list[str] | None,
) -> tuple[str | None, local_edit.Edit | None]:
    folder = page.parent
    if page.suffix.lower() == ".svg" and not manifest.get("template") and picture_edit is None:
        if removed_ids is not None and len(removed_ids) <= 1 and not section.template_binding:
            local = local_edit.plan(
                page,
                index,
                manifest,
                check,
                original,
                source,
                resource_root,
                removed=removed_ids[0] if removed_ids else None,
            )
            if local:
                return local.svg, local
        svg = svg_text.edit_text(page, identity, original, source, resource_root)
        if svg is not None:
            check.bind_svg(svg, resource_root, folder)
            return svg, None
    check.bind_section(
        parse_section(original),
        section,
        manifest["pages"][index].get("template_shapes", 0),
        resource_root,
        folder,
        template=(
            _panel_template(manifest["template"], folder, resource_root, candidate)
            if manifest.get("template")
            else None
        ),
    )
    if page.suffix.lower() == ".svg" and not check.section_keeps_actions(index):
        raise SectionError(
            "This edit would remove a transition, animation or link. Try one change at a time."
        )
    return None, None


def _bound_source(
    page: Path,
    identity: str,
    manifest: dict[str, Any],
    section: Section,
    source: str,
    resource_root: Path,
    removed_ids: list[str] | None,
) -> str:
    if manifest.get("template") or section.template_binding:
        old = ET.fromstring(page.read_bytes())
        if any(
            old.get(k) != section.template_binding.get(k)
            for k in ("data-template-slide", "data-layout")
        ):
            raise TemplateEdit("an edit cannot change the template binding")
    original = _editor_source(page, resource_root, bool(manifest.get("template")))
    # The card edits named objects. Internal importers may still replace a whole section.
    if removed_ids is not None:
        original, ids = object_ids.identify(original, identity)
        if not object_ids.matches(source, ids, removed_ids):
            raise SlideChanged(page.name)
    return original


def _save_result(
    deck: Path, index: int, resource_root: Path, receipt: dict[str, Any], problems: list[str]
) -> dict[str, Any]:
    page, base, identity, record = _page(deck, index)
    proof = _saved_draft(deck, index, resource_root, page, identity, record)
    return {
        "receipt": receipt,
        "name": page.name,
        "version": page_version(base, identity),
        **proof,
        "problems": problems,
    }


def save_slide(
    deck: Path,
    index: int,
    *,
    source: str | None = None,
    icon: IconChange | None = None,
    version: str,
    resource_root: Path,
    removed_ids: list[str] | None = None,
    picture_edit: DeckEdit | None = None,
) -> dict[str, Any]:
    """Apply a section replacement or a grouped icon operation and rebuild. Raises SectionError
    for a section the language refuses, SlideChanged and DeckChangedError as the module says.
    Returns the slide's new file name and version, and the build's errors on it (text that no
    longer fits its box, ...): its advice to the model on style is not for the user."""
    if icon is not None:
        if source is not None or removed_ids is not None:
            raise SectionError("Choose either a section save or an icon edit.")
        return _save_icon(deck, index, resource_root=resource_root, version=version, **icon)
    if source is None or len(source) > _MAX_SOURCE:
        raise SectionError("the slide is too large")
    section = parse_section(source)
    with file_lock(deck):
        page, base, identity, manifest = _page(deck, index, version)
        folder = page.parent
        original = _bound_source(
            page, identity, manifest, section, source, resource_root, removed_ids
        )
        from . import file_edit

        if (
            page.suffix == ".svg"
            and removed_ids is not None
            and picture_edit is None
            and not matches_build(deck, folder, displayed=manifest)
        ):
            receipt, problems = file_edit.save(
                deck, page, base, index, original, source, resource_root, removed_ids
            )
            return _save_result(deck, index, resource_root, receipt, problems)
        with panel_revision(deck, folder, base, template_pages=True) as (work, candidate):
            check = PanelCheck.page(
                deck, len(manifest["pages"]), index, object_ids.changes(original, source, index + 1)
            )
            svg, local = _bind_projection(
                page,
                identity,
                manifest,
                check,
                index,
                original,
                source,
                section,
                resource_root,
                candidate,
                picture_edit,
                removed_ids=removed_ids,
            )
            expected = page_size(check.prs, template=bool(manifest.get("template")))
            if section.page_size != TEMPLATE_SIZES.get(expected or ""):
                raise UnsafeRebuild(
                    "an edit cannot change the deck size", slide=index + 1, canvas=True
                )
            target = _stage_page(work, deck, page, check, index, original, source, svg)
            if local:
                report, receipt = local_edit.stage(
                    check, index, local, target, candidate, manifest, folder, resource_root
                )
            else:
                report = build_deck(
                    work,
                    candidate,
                    panel_assets=folder,
                    resource_root=resource_root,
                    recorded_as="you",
                    before_save=(
                        (lambda prs: picture_edit.plan_picture_page(index, prs))
                        if picture_edit is not None
                        else check.capture
                    ),
                )
                if picture_edit is not None:
                    if (
                        report.changed != [target.name]
                        or target.read_text(encoding="utf-8") != source
                    ):
                        raise SlideChanged(target.name)
                    receipt = picture_edit.verify_picture_page(candidate)
                else:
                    receipt = check.verify(candidate)
        built = next((p for p in report.pages if p.name == target.name), None)
        return _save_result(deck, index, resource_root, receipt, built.errors if built else [])


def _save_icon(
    deck: Path,
    index: int,
    *,
    resource_root: Path,
    version: str,
    revision: str,
    key: str,
    action: str,
    x: float | None = None,
    y: float | None = None,
    color: str | None = None,
) -> dict[str, Any]:
    """Keep the original group as the owner of the symbol across a card edit."""
    with file_lock(deck):
        page, base, identity, manifest = _page(deck, index, version)
        if page.suffix.lower() != ".svg" or manifest.get("template"):
            raise SectionError("A grouped icon needs its original SVG page.")
        folder = page.parent
        with panel_revision(deck, folder, base) as (work, candidate):
            pages = page_files(work, (".svg", ".html"))
            if any(
                _source_hash(p.read_text(encoding="utf-8")) != entry["source"]
                for p, entry in zip(pages, manifest["pages"], strict=True)
            ):
                raise SlideChanged(page.name)
            target = work / page.name
            svg = target.read_bytes().decode("utf-8")
            if revision != _source_hash(svg):
                raise SlideChanged(page.name)
            try:
                changed, remap = edit_page_icon(
                    svg,
                    slide_key=identity,
                    expected_revision=revision,
                    key=key,
                    action=action,
                    x=x,
                    y=y,
                    color=color,
                    svg_dir=folder,
                    resource_root=resource_root,
                )
            except ValueError as exc:
                raise SectionError(str(exc)) from exc
            record_state(work, pages, "coscribe")
            remember_archive(work, deck)
            check = PanelCheck.page(
                deck, len(pages), index, [f"{action} slide {index + 1} icon {key}"]
            )
            check.bind_svg(changed, resource_root, folder)
            target.write_bytes(changed.encode())
            report = build_deck(
                work,
                candidate,
                panel_assets=folder,
                resource_root=resource_root,
                recorded_as="you",
                before_save=check.capture,
            )
            receipt = check.verify(candidate)
        _, saved, identity, _ = _page(deck, index)
    return {
        "name": page.name,
        "version": page_version(saved, identity),
        "key": remap,
        "receipt": receipt,
        "problems": report.pages[index].errors,
    }


def add_slide_asset(
    deck: Path, name: str, data: bytes, *, index: int, version: str
) -> dict[str, Any]:
    """Reserve a new name only for the slide revision that requested the upload."""
    data = upright_picture(data)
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
    if not matches_build(deck, folder, displayed=record):
        if expected is not None and expected.partition(".")[0] != base[:64]:
            _refuse_if_changed(deck, record, folder)
            raise SlideChanged(deck.name)
        index = file_order.source_index(Presentation(str(deck)), record, index, deck)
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
