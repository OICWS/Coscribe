"""One proved change to a generated SVG page, inside panel_revision: only its slide is written."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from coscribe_pptx import convert_page
from coscribe_pptx.build import BuildReport, build_manifest, compile_sources, page_files
from coscribe_pptx.compiler import SVG_NS, PageReport, image_bytes
from coscribe_pptx.editing import write_parts
from coscribe_pptx.manifest import (
    MANIFEST,
    archive_digest,
    picture_inputs,
    read_manifest,
    source_hash,
    write_manifest,
)
from coscribe_pptx.section_format import CANVAS, TRANSITIONS, UnsafeRebuild, local
from coscribe_pptx.sections import TRANSITION_SECONDS
from coscribe_pptx.transitions import set_slide_transition
from coscribe_pptx.verification import VerificationError
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from . import action_targets, retained_png, svg_delete, svg_inline, svg_insert, svg_size
from .history import COMMENTS, HISTORY, read_log, record_state, state_digest
from .object_ids import bind_ids
from .panel_check import PanelCheck, Receipt, dependencies_of, links_of, pictures_of
from .picture_inputs import check_pictures
from .svg_objects import EDGES, Change, Changed, change_objects, hex6, marked_line, page_width
from .svg_text import canonical, parse

# These elements name no file. A page with any other one is built with the whole deck.
_SELF_CONTAINED = {
    f"{{{SVG_NS}}}{tag}"
    for tag in (
        *("svg", "g", "rect", "circle", "ellipse", "line", "path", "polygon", "polyline"),
        *("text", "tspan", "image", "use", "title", "desc", "metadata"),
        *("defs", "linearGradient", "radialGradient", "stop", "marker", "clipPath"),
        *("filter", "feDropShadow", "feOffset", "feGaussianBlur", "feFlood", "feColorMatrix"),
        *("feComposite", "feMerge", "feMergeNode", "feComponentTransfer", "feFuncA"),
    )
}
# What a slide may need besides its own XML. The original package keeps all of it.
_NEIGHBOURS = (RT.SLIDE_LAYOUT, RT.IMAGE, RT.NOTES_SLIDE, RT.CHART)
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_FILLS = {_A + tag for tag in ("noFill", "solidFill")}


@dataclass(frozen=True)
class Edit:
    """The new source, and the same change on the slide as it is saved. `apply` takes the
    measured values from the compiled page, and nothing else of it. `allow` names the change
    in the save check."""

    svg: str
    apply: Callable[[Any, Any], None]
    allow: Callable[[], None]


def live_inputs(
    files: list[Path],
    folder: Path,
    root: Path,
    original: bytes,
    manifest: dict[str, Any],
    target: int,
) -> dict[str, str] | None:
    # Re-read only references in the actual sources, never paths from the manifest.
    pages = []
    recovered, simple = False, True
    for i, path in enumerate(files):
        page = PageReport(path.name)
        pages.append(page)
        if path.suffix == ".html":
            # Only an unchanged, picture-free section can sit beside a local
            # edit. Check nested stacks and inline SVG too. Missing PNGs can
            # still be recovered only on the original simple all-SVG decks.
            section = ET.fromstring(path.read_text(encoding="utf-8"))
            if (
                local(section) != "section"
                or manifest["pages"][i].get("picture_inputs")
                or any(local(node) in {"img", "image"} for node in section.iter())
            ):
                return None
            simple = False
            continue
        svg = ET.fromstring(path.read_bytes())
        for node in svg.iter():
            if node.tag not in _SELF_CONTAINED:
                return None
            simple = simple and node.tag in retained_png.SIMPLE
            if node.tag == f"{{{SVG_NS}}}image":
                href = node.get("href")
                if not href or href.startswith("data:"):
                    return None
                try:
                    data = image_bytes(node, folder, root)
                except ValueError:
                    retained = retained_png.recover(original, manifest, i, path, folder, root, href)
                    if i == target or retained is None:
                        raise UnsafeRebuild(
                            "unverified linked picture", slide=i + 1, picture=True
                        ) from None
                    recovered = True
                    data = retained
                page.image_inputs.append((href, hashlib.sha256(data).hexdigest()))
    if recovered and (not simple or sum(len(p.image_inputs) for p in pages) != 1):
        return None
    return picture_inputs(pages)


def _eligible(page: Path, manifest: dict[str, Any]) -> bool:
    return (
        page.suffix == ".svg"
        and manifest.get("failing_builds") == 0
        and "package" in manifest
        and bool(manifest.get("slide_ids", {}).get(page.stem))
        and "pictures" in manifest
    )


def _sources_match(files: list[Path], manifest: dict[str, Any]) -> bool:
    return all(
        file.suffix in (".svg", ".html")
        and file.name == entry["page"]
        and source_hash(file.read_text(encoding="utf-8")) == entry["source"]
        for file, entry in zip(files, manifest["pages"], strict=True)
    )


def plan(
    page: Path,
    index: int,
    manifest: dict[str, Any],
    check: PanelCheck,
    original: str,
    source: str,
    root: Path,
    *,
    removed: str | None = None,
) -> Edit | None:
    """The edit as a change of this one slide, or None where only a full build can make it."""
    if not _eligible(page, manifest):
        return None
    edit = _objects(page, index, manifest, check, original, source, root, removed)
    if edit is None:
        return None
    files = page_files(page.parent, (".svg", ".html"))
    if not _sources_match(files, manifest):
        return None
    inputs = live_inputs(files, page.parent, root, check.original, manifest, index)
    if inputs is None:
        return None
    check_pictures(manifest, inputs, restoring=True)
    groups = _trial(page, index, check, edit, root)
    if groups is None:
        return None
    edit.allow()
    for group in groups:
        inner = f"slide {index + 1} shape {group}"
        check.scope.consequences.update(f"{edge} {inner}" for edge in (*EDGES, "members"))
    return edit


def _compile(page: Path, svg: str, root: Path) -> Any:
    slides: list[Any] = []
    with TemporaryDirectory() as scratch:
        compile_sources(
            [(page.name, svg)],
            Path(scratch) / "slide.pptx",
            sections=False,
            assets=page.parent,
            resource_root=root,
            before_save=lambda prs: slides.append(prs.slides[0]),
        )
    return slides[0]


def _trial(page: Path, index: int, check: PanelCheck, edit: Edit, root: Path) -> list[str] | None:
    """The groups that get a new frame, or None when the edited page differs from the saved
    slide in more than the edit names. A full build can still save that one."""
    saved = Presentation(BytesIO(check.original)).slides[index]
    built = _compile(page, edit.svg, root)
    try:
        groups = _project(saved, built, edit)
    except VerificationError:
        return None
    return groups if saved.part.blob == built.part.blob else None


def _project(saved: Any, built: Any, edit: Edit) -> list[str]:
    edit.apply(saved, built)
    return _regroup(saved, built)


def _regroup(saved: Any, built: Any) -> list[str]:
    """Take the new frames of the groups. A frame is measured from everything the page's source
    has in the group, also from a title, which the slide keeps outside it. With the same
    numbers outside and inside, no member moves."""
    changed = []
    groups = [list(slide.element.iter(_P + "grpSp")) for slide in (saved, built)]
    if len(groups[0]) != len(groups[1]):
        raise VerificationError("PowerPoint save refused, unexpected group.")
    for group, projected in zip(*groups, strict=True):
        old, new = _transform(group), _transform(projected)
        if etree.tostring(old, with_tail=False) == etree.tostring(new, with_tail=False):
            continue
        for frame in (old, new):
            if dict(frame.attrib) or _numbers(frame, "off", "ext") != _numbers(
                frame, "chOff", "chExt"
            ):
                raise VerificationError("PowerPoint save refused, unexpected group.")
        old.getparent().replace(old, deepcopy(new))
        changed.append(group.find(f"./*/{_P}cNvPr").get("id"))
    return changed


def _named(slide: Any) -> dict[str, list[Any]]:
    shapes: dict[str, list[Any]] = {}
    for node in slide.element.iter(_P + "cNvPr"):
        shapes.setdefault(node.get("name", ""), []).append(node.getparent().getparent())
    return shapes


def _same_neighbours(saved: Any, built: Any) -> bool:
    return (
        pictures_of(saved.part) == pictures_of(built.part)
        and links_of(saved.part) == links_of(built.part)
        and dependencies_of(saved.part, 1) == dependencies_of(built.part, 1)
    )


def _identify(
    built: Any, change: Change, changed: Changed, build: Callable[[str], Any]
) -> str | None:
    """The number of the one shape that the object became on the slide."""
    shapes = _named(built).get(change.key, [])
    if not shapes and (marked := marked_line(changed.labelled, change.key)) is not None:
        # The compiler gives a line no name.
        thick = [etree.tostring(shape) for shape in build(marked).element.iter(_P + "sp")]
        plain = list(built.element.iter(_P + "sp"))
        shapes = [a for a, b in zip(plain, thick, strict=True) if etree.tostring(a) != b]
    if len(shapes) != 1:
        return None
    number: str = shapes[0].find(f"./*/{_P}cNvPr").get("id")
    return number


def _shape_ids(slide: Any, changed: Changed, build: Callable[[str], Any]) -> dict[str, str] | None:
    """Building the page as it is must give the saved slide. Then its shapes have the numbers
    of the saved ones."""
    built = build(changed.labelled)
    ids: dict[str, str] = {}
    for change in changed.changes:
        ident = _identify(built, change, changed, build)
        if ident is None:
            return None
        ids[change.key] = ident
    made = {n.get("id"): n for n in built.element.iter(_P + "cNvPr")}
    old = {n.get("id"): n.get("name", "") for n in slide.element.iter(_P + "cNvPr")}
    for ident in ids.values():
        if ident not in old:
            return None
        made[ident].set("name", old[ident])
    if slide.part.blob != built.part.blob or not _same_neighbours(slide, built):
        return None
    return ids


def _transition(
    page: Path,
    identity: str,
    original: str,
    source: str,
    root: Path,
    check: PanelCheck,
    index: int,
) -> Edit | None:
    """The Properties panel can change the effect. It has no duration control."""
    if "data-transition" not in original and "data-transition" not in source:
        return None
    before, after = parse(original), parse(source)
    old = before.attrib.pop("data-transition", None)
    name = after.attrib.pop("data-transition", None)
    if old is None and name is None:
        return None
    if canonical(before) != canonical(after):
        return None
    effect = "none" if name is None else TRANSITIONS[name]
    raw = page.read_text(encoding="utf-8")
    svg = parse(raw)
    prior = svg.attrib.pop("data-transition", None)
    duration = svg.attrib.pop("data-transition-ms", None)
    if duration is None:
        seconds = 1.0 if prior else TRANSITION_SECONDS
    else:
        seconds = int(duration) / 1000
    if name is not None:
        svg.set("data-transition", effect)
        svg.set("data-transition-ms", str(round(seconds * 1000)))
    updated = etree.tostring(svg, encoding="unicode")
    rendered, _ = convert_page(updated, svg_dir=page.parent, resource_root=root)
    made = parse(rendered)
    bind_ids(made, identity)
    if canonical(made) != canonical(parse(source)):
        return None
    slide = check.prs.slides[index]
    built = _compile(page, raw, root)
    if slide.part.blob != built.part.blob or not _same_neighbours(slide, built):
        return None

    def apply(saved: Any, projected: Any) -> None:
        set_slide_transition(saved.element, effect, seconds)
        # A removed effect can leave unused namespace declarations on
        # the slide. Keep every unrelated prefix and the in-use ones.
        extensions = {"mc", "p14", "p15", "p159"}
        keep = {
            prefix
            for node in saved.element.iter()
            for prefix in node.nsmap
            if prefix and prefix not in extensions
        }
        etree.cleanup_namespaces(saved.element, keep_ns_prefixes=list(keep))

    return Edit(updated, apply, lambda: check.scope.slide_field(index + 1, "transition"))


def _add_box(
    page: Path, box: svg_insert.Insertion, check: PanelCheck, index: int, root: Path
) -> Edit | None:
    built = _compile(page, box.svg, root)
    shapes = _named(built).get(box.key, [])
    if len(shapes) != 1:
        return None
    number = shapes[0].find(f"./*/{_P}cNvPr").get("id")
    slide = check.prs.slides[index]
    if box.key in _named(slide) or any(
        n.get("id") == number for n in slide.element.iter(_P + "cNvPr")
    ):
        return None

    def apply(saved: Any, projected: Any) -> None:
        shape = deepcopy(box.shape)
        shape.find(f"./*/{_P}cNvPr").set("id", number)
        saved.shapes._spTree.append(shape)

    def allow() -> None:
        check.scope.request(index + 1, int(number), "shape")

    return Edit(box.svg, apply, allow)


def _objects(
    page: Path,
    index: int,
    manifest: dict[str, Any],
    check: PanelCheck,
    original: str,
    source: str,
    root: Path,
    removed: str | None,
) -> Edit | None:
    slide = check.prs.slides[index]
    if any(rel.is_external or rel.reltype not in _NEIGHBOURS for rel in slide.part.rels.values()):
        return None
    motion = _transition(
        page, manifest["slide_ids"][page.stem], original, source, root, check, index
    )
    if motion is not None:
        return motion
    width = page_width(page.read_text(encoding="utf-8"))
    args = (page, manifest["slide_ids"][page.stem], original, source, root, CANVAS[0] / width)
    changed, selection = _select_change(args, removed)
    if changed is None:
        if removed is not None:
            return None
        box = svg_insert.project(*args)
        if box is None:
            return None
        raw = page.read_text(encoding="utf-8")
        original_page = Changed(raw, raw, (), CANVAS[0] / width)
        if _shape_ids(slide, original_page, lambda svg: _compile(page, svg, root)) is None:
            return None
        return _add_box(page, box, check, index, root)

    changed = action_targets.bind(slide, changed, lambda svg: _compile(page, svg, root))
    ids = _shape_ids(slide, changed, lambda svg: _compile(page, svg, root))
    if ids is None:
        return None
    return _apply_objects(check, index, changed, selection, ids, removed)


def _select_change(
    args: tuple[Path, str, str, str, Path, float], removed: str | None
) -> tuple[Changed | None, svg_inline.Selection | None]:
    if removed is not None:
        return svg_delete.project(*args, removed), None
    changed = change_objects(*args)
    if changed is not None:
        return changed, None
    selection = svg_inline.project(*args)
    if selection is not None:
        return selection.page, selection
    return svg_size.project(*args) or svg_insert.retype(*args), None


def _apply_objects(
    check: PanelCheck,
    index: int,
    changed: Changed,
    selection: svg_inline.Selection | None,
    ids: dict[str, str],
    removed: str | None,
) -> Edit:
    slide = check.prs.slides[index]
    if removed is not None:
        number = ids[removed]

        def delete(saved: Any, built: Any) -> None:
            shape = _shape(saved, number)
            if shape.tag != _P + "sp":
                raise VerificationError("PowerPoint save refused, unexpected object to delete.")
            shape.getparent().remove(shape)

        def allow_delete() -> None:
            check.scope.request(index + 1, int(number), "delete")

        return Edit(svg_delete.reserve(changed.svg, number), delete, allow_delete)
    px = check.prs.slide_width / CANVAS[0]

    def allow() -> None:
        if selection is not None:
            change = selection.page.changes[0]
            ident = ids[change.key]
            check.scope.request(index + 1, int(ident), "text_format")
            at = f"slide {index + 1} shape {ident}"
            # Splitting one text run changes the run boundaries reported as
            # words. The trial independently proves every character and style.
            check.scope.consequences.add(f"words {at}")
            check.scope.consequences.update(f"{edge} {at}" for edge in change.edges)
            if _shape(slide, ident).find(f"./*/{_P}cNvPr").get("name") != change.key:
                check.scope.consequences.add(f"name {at}")
            return
        for change in changed.changes:
            _allow(check, index + 1, slide, ids[change.key], change)

    def apply(saved: Any, built: Any) -> None:
        if selection is not None:
            ident = ids[selection.page.changes[0].key]
            svg_inline.apply(selection, _shape(saved, ident), _shape(built, ident), px)
            return
        for change in changed.changes:
            _apply(saved, built, ids[change.key], change, px, changed.scale)

    return Edit(changed.svg, apply, allow)


def _shape(slide: Any, ident: str) -> Any:
    found = [n for n in slide.element.iter(_P + "cNvPr") if n.get("id") == ident]
    if len(found) != 1:
        raise VerificationError("PowerPoint save refused, ambiguous object.")
    return found[0].getparent().getparent()


def _fills(shape: Any, change: Change) -> list[Any]:
    """Where the shape holds the colour that the change names."""
    if not change.is_text:
        holders = [shape.find(_P + "spPr")]
    else:
        holders = list(shape.iterfind(f"{_P}txBody/{_A}p/*/{_A}rPr"))
        # A wrapping text box also carries the last run's colour at
        # the paragraph end. It must pass the same exact colour check.
        holders.extend(shape.iterfind(f"{_P}txBody/{_A}p/{_A}endParaRPr"))
    return [child for holder in holders for child in holder if child.tag in _FILLS]


def _words(shape: Any) -> list[Any]:
    return list(shape.iterfind(f"{_P}txBody/{_A}p/{_A}r/{_A}t"))


def _apply_look(shape: Any, projected: Any, change: Change) -> None:
    if change.words:
        for old, new in zip(_words(shape), _words(projected), strict=True):
            old.text = new.text
        said = "".join("".join(node.text or "" for node in _words(shape)).split())
        if said != "".join("".join(change.words).split()):
            raise VerificationError("PowerPoint save refused, unexpected words.")
    if change.colour:
        colour = hex6(change.colour)
        painted = False
        for old, new in zip(_fills(shape, change), _fills(projected, change), strict=True):
            if etree.tostring(old) == etree.tostring(new):
                continue
            if [n.get("val") for n in new] != [colour]:
                raise VerificationError("PowerPoint save refused, unexpected colour.")
            old.getparent().replace(old, deepcopy(new))
            painted = True
        if not painted:
            raise VerificationError("PowerPoint save refused, missing colour.")


def _allow(check: PanelCheck, number: int, slide: Any, ident: str, change: Change) -> None:
    for edge in change.edges:
        check.scope.request(number, int(ident), edge)
    shape = _shape(slide, ident)
    allowed = check.scope.consequences
    at = f"slide {number} shape {ident}"
    if shape.find(f"./*/{_P}cNvPr").get("name") != change.key:
        allowed.add(f"name {at}")
    if change.words:
        check.scope.request(number, int(ident), "text")
        if not isinstance(change, svg_insert.Retyped):
            allowed.add(f"width {at}")
    if change.colour:
        check.scope.request(number, int(ident), "text_color" if change.is_text else "fill")
        if change.is_text and shape.find(f"{_P}txBody/{_A}p/{_A}endParaRPr") is not None:
            check.scope.request(number, int(ident), "paragraph_end_color")
    if isinstance(change, svg_size.Sized):
        check.scope.request(number, int(ident), "text_format")
    elif change.resized:
        # Round corners and the visible part of a picture keep their size on the page.
        allowed.update((f"geometry {at}", f"crop {at}"))
        # A picture that keeps its proportions sits in the middle of its frame.
        allowed.update(f"{edge} {at}" for edge in EDGES)


def _transform(shape: Any) -> Any:
    node = shape.find(f"{_P}spPr/{_A}xfrm")
    if node is None:
        node = shape.find(f"{_P}grpSpPr/{_A}xfrm")
    if node is None:
        raise VerificationError("PowerPoint save refused, missing frame.")
    return node


def _numbers(transform: Any, *tags: str) -> tuple[int, ...]:
    return tuple(int(v) for tag in tags for v in transform.find(_A + tag).attrib.values())


def _replace(shape: Any, projected: Any, path: str) -> None:
    old, new = shape.find(path), projected.find(path)
    if old is not None and new is not None:
        old.getparent().replace(old, deepcopy(new))
    elif old is not new:
        raise VerificationError("PowerPoint save refused, unexpected object.")


def _apply(saved: Any, built: Any, ident: str, change: Change, px: float, page_px: float) -> None:
    shape, projected = _shape(saved, ident), _shape(built, ident)
    if isinstance(change, svg_insert.Retyped):
        change.apply(shape)
        return
    old, new = _transform(shape), _transform(projected)
    if dict(old.attrib) != dict(new.attrib):
        raise VerificationError("PowerPoint save refused, unexpected rotation.")
    if shape.tag != _P + "pic":
        # The frame the file gets is the one that was asked for, not only what the page says.
        # A text also has the room its frame leaves out, so it is measured by its distance.
        before, after = _numbers(old, "off", "ext"), _numbers(new, "off", "ext")
        frames = [change.before, change.after]
        if shape.find(f"{_P}spPr/{_A}custGeom") is not None:
            # A flat line still gets one pixel of the page.
            frames = [(x, y, max(w, page_px), max(h, page_px)) for x, y, w, h in frames]
        asked = [(b - a) * px for a, b in zip(*frames, strict=True)]
        got = [b - a for a, b in zip(before, after, strict=True)]
        if change.words:
            # The compiler measures the new line.
            asked[2] = got[2]
        if any(abs(a - b) > 0.05 * px for a, b in zip(asked, got, strict=True)):
            raise VerificationError("PowerPoint save refused, unexpected frame.")
    name = projected.find(f"./*/{_P}cNvPr").get("name")
    if name not in (shape.find(f"./*/{_P}cNvPr").get("name"), change.key):
        raise VerificationError("PowerPoint save refused, unexpected name.")
    shape.find(f"./*/{_P}cNvPr").set("name", name)
    old.getparent().replace(old, deepcopy(new))
    _apply_look(shape, projected, change)
    if isinstance(change, svg_size.Sized):
        svg_size.apply(shape, change, px)
    if change.resized:
        _replace(shape, projected, f"{_P}spPr/{_A}prstGeom/{_A}avLst")
        _replace(shape, projected, f"{_P}spPr/{_A}custGeom")
        if shape.tag == _P + "pic":
            _replace(shape, projected, f"{_P}blipFill/{_A}srcRect")


def stage(
    check: PanelCheck,
    index: int,
    edit: Edit,
    target: Path,
    candidate: Path,
    manifest: dict[str, Any],
    folder: Path,
    root: Path,
) -> tuple[BuildReport, Receipt]:
    work = target.parent
    files = page_files(work, (".svg", ".html"))
    texts = [(path.name, path.read_text(encoding="utf-8")) for path in files]
    if texts[index] != (target.name, edit.svg):
        raise VerificationError("PowerPoint save refused, unexpected source.")
    slide = check.prs.slides[index]
    part = str(slide.part.partname).lstrip("/")
    if check.scope.slides.get(part) != index + 1:
        raise VerificationError("PowerPoint save refused, unexpected slide identity.")

    def project(rebuilt: Any) -> None:
        _verify_projection(check.prs, slide, rebuilt, edit)

    compiled = compile_sources(
        [texts[index]],
        candidate,
        sections=False,
        assets=folder,
        resource_root=root,
        before_save=project,
    )
    page = compiled.pages[0]
    if page.unsafe_to_publish:
        raise UnsafeRebuild(
            "unsafe edit",
            slide=index + 1,
            canvas=page.canvas_mismatch,
            picture=page.picture_error,
        )
    approved = slide.part.blob
    check.planned[part] = approved
    with (
        ZipFile(BytesIO(check.original)) as package,
        ZipFile(candidate, "w", ZIP_DEFLATED) as result,
    ):
        write_parts(package, result, {part: approved})
    with ZipFile(BytesIO(check.original)) as before, ZipFile(candidate) as after:
        if before.namelist() != after.namelist() or any(
            after.read(name) != (approved if name == part else before.read(name))
            for name in before.namelist()
        ):
            raise VerificationError("PowerPoint save refused, unexpected package change.")
    pages = [PageReport(name) for name, _ in texts]
    pages[index] = page
    report = BuildReport(candidate, pages)
    # The plan already proved these inputs. Check the live files a second time
    # only after the package, receipt and history have all been prepared.
    record = build_manifest(
        report, candidate, texts, manifest, manifest["pictures"], fonts=manifest.get("fonts")
    )
    if report.changed != [target.name]:
        raise VerificationError("PowerPoint save refused, unexpected source change.")
    for old, new in zip(manifest["pages"], record["pages"], strict=True):
        # A local change must never re-certify a conflicting chart or
        # picture on a page the user did not edit.
        if (
            old["source"] == new["source"]
            and "assets" in old
            and new.get("assets") != old["assets"]
        ):
            raise VerificationError("PowerPoint save refused, inconsistent slide assets.")
        if (
            old.get("picture_inputs")
            and new["source"] == old["source"]
            and new["slide"] == old["slide"]
        ):
            new["picture_inputs"] = old["picture_inputs"]
    record["slide_ids"] = manifest["slide_ids"]
    write_manifest(work, record)
    record_state(work, files, "you")
    # Undo only collects the final ZIP times lazily on all-SVG decks.
    # Record this local SVG edit while its candidate is still private.
    if any(page.suffix == ".html" for page in files):
        from .history import remember_archive

        remember_archive(work, candidate)
    receipt = check.verify(candidate)
    verify_revision(work, candidate, record, files)
    pictures = live_inputs(files, folder, root, check.original, manifest, index)
    if pictures is None:
        raise UnsafeRebuild("unavailable picture")
    check_pictures(manifest, pictures, restoring=True)
    return report, receipt


def verify_revision(
    work: Path, candidate: Path, record: dict[str, Any], files: list[Path], *, author: str = "you"
) -> None:
    """Bind the final staging directory to the exact package and authorized sources."""
    if (
        read_manifest(work / MANIFEST) != record
        or archive_digest(candidate, record["package"]) != record["archive"]
        or page_files(work, (".svg", ".html")) != files
        or any(
            source_hash(path.read_text(encoding="utf-8")) != entry["source"]
            for path, entry in zip(files, record["pages"], strict=True)
        )
    ):
        raise VerificationError("PowerPoint save refused, staged revision changed.")
    log = read_log(work)
    if log["at"] < 0 or log["at"] != len(log["states"]) - 1:
        raise VerificationError("PowerPoint save refused, missing undo state.")
    state = log["states"][log["at"]]
    snapshot = work / HISTORY / state["dir"]
    members = [*files, work / COMMENTS] if (work / COMMENTS).is_file() else files
    if (
        state.get("by") != author
        or any(state.get(key) != record.get(key) for key in ("slide_ids", "pictures", "template"))
        or state.get("digest") != state_digest(work, files)
        or not snapshot.is_dir()
        or {p.name for p in snapshot.iterdir()} != {p.name for p in members}
        or any((snapshot / path.name).read_bytes() != path.read_bytes() for path in members)
    ):
        raise VerificationError("PowerPoint save refused, inconsistent undo state.")


def _verify_projection(prs: Any, slide: Any, rebuilt: Any, edit: Edit) -> None:
    # Everything except what the edit names must match the original XML, siblings included.
    projected = rebuilt.slides[0]
    _project(slide, projected, edit)
    if slide.part.blob != projected.part.blob or (prs.slide_width, prs.slide_height) != (
        rebuilt.slide_width,
        rebuilt.slide_height,
    ):
        raise VerificationError("PowerPoint save refused, unexpected changes.")
