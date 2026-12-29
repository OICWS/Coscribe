"""Bind a panel operation to the compiler's intended parts before it writes the ZIP."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from coscribe_pptx.compiler import EMU_PER_PX, add_page
from coscribe_pptx.rendering import scale_charts, scale_drawing
from coscribe_pptx.section_format import CANVAS, Section, UnsafeRebuild, local
from coscribe_pptx.sections import PAGE_CANVAS, project_section
from coscribe_pptx.verification import EditScope, VerificationError
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.serialized import _ContentTypesItem
from pptx.oxml.ns import qn

from .history import slide_id

Receipt = dict[str, list[str]]


def pictures_of(part: Any) -> dict[str, bytes]:
    # The media filenames are numbered by first use, so compare resolved content.
    return {
        rel.rId: rel.target_part.blob
        for rel in part.rels.values()
        if rel.reltype == RT.IMAGE and not rel.is_external
    }


def _inherited_pictures(parts: list[Any]) -> dict[tuple[str, str], bytes]:
    # A logo can be shared by a layout and an editable slide. Its filename
    # can move in the media directory, but the inherited use is immutable.
    layers = {CT.PML_SLIDE_MASTER, CT.PML_SLIDE_LAYOUT, CT.PML_NOTES_MASTER, CT.PML_HANDOUT_MASTER}
    return {
        (str(part.partname), rid): data
        for part in parts
        if part.content_type in layers
        for rid, data in pictures_of(part).items()
    }


def links_of(part: Any) -> dict[str, tuple[str, bool, str]]:
    """Bind the destinations behind the drawing's relationship IDs.

    Images, charts and notes have content checks that survive renumbering.
    For all other relationships (including external hyperlinks and layouts)
    the target itself must match. Never fetch an external destination.
    """
    return {
        rel.rId: (rel.reltype, rel.is_external, rel.target_ref)
        for rel in part.rels.values()
        if rel.is_external
        or (
            rel.reltype not in (RT.IMAGE, RT.NOTES_SLIDE)
            and not rel.reltype.endswith(("/chart", "/chartEx"))
        )
    }


def _picture_sources(section: Section) -> list[str]:
    return [
        node.get("src") or node.get("href") or node.get("{http://www.w3.org/1999/xlink}href") or ""
        for element, _ in section.elements
        for node in element.iter()
        if local(node) in ("img", "image")
    ]


def _picture_bindings(slide: Any, template_shapes: int) -> tuple[list[bytes], list[bytes]]:
    """Resolve every image use, including a template logo and an SVG's fallback.

    The compiler may share one image part across several objects or allocate
    fresh relationship IDs. Compare bytes in drawing order, not part names.
    """
    images = pictures_of(slide.part)
    embed = qn("r:embed")
    used = set()

    def resolve(element: Any) -> list[bytes]:
        values = []
        for node in element.iter():
            rid = node.get(embed)
            if rid is None:
                continue
            if rid not in images:
                raise VerificationError("Missing picture relationship")
            used.add(rid)
            values.append(images[rid])
        return values

    artwork = [data for bg in slide.element.xpath("./p:cSld/p:bg") for data in resolve(bg)]
    page: list[bytes] = []
    for index, shape in enumerate(slide.shapes):
        target = artwork if index < template_shapes else page
        target.extend(resolve(shape.element))
    if used != images.keys():
        raise VerificationError("Unbound picture relationship")
    return artwork, page


def _workbook(blob: bytes) -> dict[str, bytes]:
    """Ignore ZIP metadata and the chart writer's own two timestamps only."""
    result = {}
    try:
        with ZipFile(BytesIO(blob)) as book:
            for member in book.infolist():
                name = member.filename
                if name in result:
                    raise VerificationError("Ambiguous embedded workbook")
                data = book.read(member)
                if name == "docProps/core.xml":
                    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False))
                    for key in ("created", "modified"):
                        stamp = root.find(f"{{http://purl.org/dc/terms/}}{key}")
                        if stamp is not None:
                            stamp.text = None
                    data = etree.tostring(root)
                result[name] = sha256(data).digest()
    except (BadZipFile, etree.XMLSyntaxError) as exc:
        raise VerificationError("Invalid embedded workbook") from exc
    return result


def _chart_specs(section: Section) -> list[str | None]:
    return [element.text for element, _ in section.elements if local(element) == "x-chart"]


def _bindings(part: Any) -> dict[str, Any]:
    """A picture insertion can renumber every later rId. Follow chart references
    in drawing order so swapping two targets still changes both bindings."""
    charts = {
        rel.rId: rel for rel in part.rels.values() if rel.reltype.endswith(("/chart", "/chartEx"))
    }
    bound = {}
    used = set()
    extended = "{http://schemas.microsoft.com/office/drawing/2014/chartex}chart"
    for index, chart in enumerate(part.slide.element.iter(qn("c:chart"), extended)):
        rid = chart.get(qn("r:id"))
        if rid not in charts:
            raise VerificationError("Missing chart relationship")
        bound[f"chart {index}"] = charts[rid]
        used.add(rid)
    if used != charts.keys():
        raise VerificationError("Unbound chart relationship")
    for rel in part.rels.values():
        if rel.reltype == RT.NOTES_SLIDE:
            if "notes" in bound:
                raise VerificationError("Ambiguous notes relationship")
            bound["notes"] = rel
    return bound


def dependencies_of(part: Any, scale: float) -> dict[tuple[str, str], Any]:
    found = {}
    for slot, rel in _bindings(part).items():
        if rel.is_external:
            raise VerificationError("External chart or notes relationship")
        target = rel.target_part
        data = target.blob
        if scale != 1 and rel.reltype != RT.NOTES_SLIDE:
            name = str(target.partname).lstrip("/")
            charts = {name: data}
            scale_charts(charts, scale)
            data = charts[name]
        root = etree.fromstring(
            data, etree.XMLParser(resolve_entities=False, remove_blank_text=True)
        )
        children = {}
        for child in target.rels.values():
            if child.reltype == RT.SLIDE and child.target_part is part:
                continue  # Notes point back to this slide, including after a move.
            if child.is_external:
                value = child.target_ref
            else:
                value = child.target_part.blob
                if child.reltype == RT.PACKAGE:
                    value = _workbook(value)
            children[child.rId, child.reltype] = value
        found[slot, rel.reltype] = (etree.tostring(root, method="c14n"), children)
    return found


def _presentation_settings(
    prs: Any, *, resize: bool, notes_changed: bool
) -> tuple[bytes, list[tuple[str, bool, str]]]:
    """Remove only the structural fields already checked against the operation."""
    root = deepcopy(prs.element)
    order = root.sldIdLst
    if order is None:
        raise VerificationError("Missing presentation slide list")
    # The generated deck numbers slides in build order. Each of those slide
    # parts has already been checked against its intended content in capture.
    slide_ids = {ref.rId for ref in order}
    linked = {rel.rId for rel in prs.part.rels.values() if rel.reltype == RT.SLIDE}
    if linked != slide_ids or len(slide_ids) != len(prs.slides):
        raise VerificationError("Invalid presentation slide relationships")
    for index, ref in enumerate(list(order), 1):
        rel = prs.part.rels[ref.rId]
        if rel.is_external or rel.target_ref != f"slides/slide{index}.xml":
            raise VerificationError("Invalid presentation slide target")
        order.remove(ref)
    if resize:
        for size in root.xpath("./p:sldSz"):
            for field in ("cx", "cy"):
                size.attrib.pop(field, None)
    links = []
    for rel in prs.part.rels.values():
        if rel.reltype == RT.SLIDE:
            continue
        if rel.reltype == RT.NOTES_MASTER and not rel.is_external:
            # The first note adds this master and the last one retires it.
            if notes_changed and rel.target_ref == "notesMasters/notesMaster1.xml":
                continue
        links.append((rel.reltype, rel.is_external, rel.target_ref))
    # The build numbers relationships in the order it needs them, so compare what they lead to.
    link = qn("r:id")
    for node in root.iter():
        rid = node.get(link)
        if rid is not None:
            if rid not in prs.part.rels:
                raise VerificationError("Missing presentation relationship")
            node.set(link, prs.part.rels[rid].target_ref)
    return etree.tostring(root, method="c14n"), sorted(links)


def _same_slide(old: bytes, new: bytes, scale: float) -> bool:
    if old == new and scale == 1:
        return True
    parser = etree.XMLParser(resolve_entities=False, remove_blank_text=True)
    before, after = (etree.fromstring(data, parser) for data in (old, new))
    # The compiler rounds physical lengths on conversion. Compare in the
    # smaller canvas even on undo, so no rounded measurement has to be inverted.
    if scale < 1:
        scale_drawing(before, scale)
    elif scale > 1:
        scale_drawing(after, 1 / scale)
    return bool(etree.tostring(before, method="c14n") == etree.tostring(after, method="c14n"))


def _artwork(shapes: list[Any]) -> list[str]:
    # template.renumber allocates IDs above the last page object. Compare by
    # position within the copied artwork, keeping each connector's actual target.
    copies = [deepcopy(shape.element) for shape in shapes]
    ids: dict[str, str] = {}
    for element in copies:
        for node in element.xpath(".//p:cNvPr"):
            old = node.get("id")
            if not old or old in ids:
                raise VerificationError("Ambiguous template artwork ID")
            ids[old] = f"art-{len(ids)}"
            node.set("id", ids[old])
    for element in copies:
        for link in element.xpath(".//a:stCxn | .//a:endCxn"):
            target = link.get("id")
            if target in ids:
                link.set("id", ids[target])
    return [str(element.xml) for element in copies]


class PanelCheck:
    """Retained positions refer to the old slide, even if its part number changes."""

    def __init__(self, deck: Path, retained: list[int | None], requested: list[str]) -> None:
        self.original = deck.read_bytes()
        self.prs = Presentation(BytesIO(self.original))
        self.scope = EditScope(self.prs)
        self.retained = retained
        self.requested = requested
        self.planned: dict[str, bytes | None] = {}
        self.unverified: list[str] = []
        self.collateral: list[str] = []
        self.restored_pictures: set[str] = set()
        self.projection: Any | None = None
        self.source_keys: dict[int, str] = {}
        self.submitted_dependencies: dict[tuple[str, str], Any] | None = None
        self.submitted_pictures: list[bytes] | None = None
        self.template_shapes = 0
        self.inserted = False
        self.svg_slide: bytes | None = None

    @classmethod
    def page(cls, deck: Path, count: int, index: int, fields: list[str]) -> PanelCheck:
        return cls(deck, [i if i != index else None for i in range(count)], fields)

    def bind_svg(self, source: str, resource_root: Path, folder: Path) -> None:
        """Project the edited SVG independently, before writing the staged page.

        Deleting an icon can renumber its neighbours. The source projection
        provides the expected drawing, while media and charts stay bound to
        the old slide. Preserve the mixed deck's full-HD conversion.
        """
        width, height = self.prs.slide_width, self.prs.slide_height
        if width is None or height is None:
            raise UnsafeRebuild("missing slide size")
        detached = Presentation()
        detached.slide_width, detached.slide_height = width, height
        size = width // EMU_PER_PX, height // EMU_PER_PX
        report, _ = add_page(
            detached,
            "edited.svg",
            source,
            size,
            resource_root,
            folder,
            section_canvas=CANVAS if size == PAGE_CANVAS else None,
        )
        if report.errors:
            raise UnsafeRebuild(
                "unsafe rebuild",
                slide=self.retained.index(None) + 1,
                canvas=report.canvas_mismatch,
                picture=report.picture_error,
            )
        self.svg_slide = detached.slides[0].part.blob

    def bind_section(
        self,
        original: Section | None,
        section: Section,
        template_shapes: int,
        resource_root: Path,
        folder: Path,
        template: Path | None = None,
    ) -> None:
        self.template_shapes = template_shapes
        self.inserted = original is None
        projected, self.source_keys = project_section(
            section, resource_root, folder, template, slide_number=self.retained.index(None) + 1
        )
        self.projection = projected
        # The drawing may be rebuilt, but only changed inputs can authorize
        # replacing the actual chart, notes or picture data.
        if (
            original is None
            or original.notes != section.notes
            or _chart_specs(original) != _chart_specs(section)
        ):
            self.submitted_dependencies = dependencies_of(projected.part, 1)
        if original is None or _picture_sources(original) != _picture_sources(section):
            _, self.submitted_pictures = _picture_bindings(projected, template_shapes)

    def section_keeps_actions(self, index: int) -> bool:
        """Only a template can carry its own links through an SVG conversion."""
        slide = self.prs.slides[index]
        if slide.element.xpath(".//p:transition | .//p:timing"):
            return False
        query = ".//a:hlinkClick | .//a:hlinkHover"
        links = slide.element.xpath(query)
        if not links:
            return True
        if not self.template_shapes or self.projection is None:
            return False
        # A link must belong to the copied artwork, with an identical
        # drawing and destination in the independent template projection.
        artwork = list(slide.shapes)[: self.template_shapes]
        return (
            sum(len(shape.element.xpath(query)) for shape in artwork) == len(links)
            and _artwork(artwork) == _artwork(list(self.projection.shapes)[: self.template_shapes])
            and links_of(slide.part) == links_of(self.projection.part)
        )

    def _check_objects(self, prior: Any, slide: Any, number: int) -> None:
        artwork, pictures = _picture_bindings(slide, self.template_shapes)
        old_art, old_pictures = (
            ([], []) if prior is None else _picture_bindings(prior, self.template_shapes)
        )
        expected = self.submitted_pictures if self.submitted_pictures is not None else old_pictures
        if old_art != artwork or expected != pictures:
            self.collateral.append(f"picture slide {number}")

        shapes = list(slide.shapes)
        if self.template_shapes:
            old = list(prior.shapes)[: self.template_shapes]
            copied = shapes[: self.template_shapes]
            if _artwork(old) != _artwork(copied):
                self.collateral.append(f"template artwork slide {number}")
        # Check the full tree, including nested SVG labels, transforms, run
        # formatting, table cells and timing. Relationship payloads are checked
        # separately. Native IDs are local to the submitted drawing order.
        assert self.projection is not None
        if _same_slide(self.projection.part.blob, slide.part.blob, 1):
            return
        planned = list(self.projection.shapes)[self.template_shapes :]
        objects = shapes[self.template_shapes :]
        if len(objects) != len(planned):
            self.collateral.append(f"object count slide {number}")
            return
        for shape, member in zip(objects, planned, strict=True):
            if etree.tostring(shape.element) != etree.tostring(member.element):
                key = self.source_keys.get(member.shape_id, "(anonymous)")
                self.collateral.append(f"drawing slide {number} object {key}")
                return
        self.collateral.append(f"drawing slide {number}")

    @classmethod
    def history(
        cls, deck: Path, manifest: dict[str, Any], restored: list[Path], state: dict[str, Any]
    ) -> PanelCheck:
        from coscribe_pptx.manifest import source_hash

        # Only the checked history snapshot can name changed pages. Never infer
        # permission from differences in the candidate returned by the writer.
        old = {slide_id(manifest, Path(p["page"]).stem): i for i, p in enumerate(manifest["pages"])}
        ids = [slide_id(state, page.stem) for page in restored]
        requested = ["slide order"] if list(old) != ids else []
        retained = []
        for number, (key, page) in enumerate(zip(ids, restored, strict=True), 1):
            index = old.get(key)
            if index is None or (
                manifest["pages"][index]["source"] != source_hash(page.read_text(encoding="utf-8"))
            ):
                requested.append(f"restore slide {number}")
                index = None
            retained.append(index)
        check = cls(deck, retained, requested)
        old_images = manifest.get("pictures", {})
        check.restored_pictures = {
            digest
            for key, digest in state.get("pictures", {}).items()
            if old_images.get(key) != digest
        }
        return check

    def capture(self, prs: Any) -> None:
        """Bind exact pre-serialization bytes for affected slides and their dependencies."""
        slides = list(prs.slides)
        if len(slides) != len(self.retained):
            raise VerificationError("PowerPoint save refused, collateral slide count")
        originals = list(self.prs.slides)
        size = self.prs.slide_width, self.prs.slide_height
        new_size = prs.slide_width, prs.slide_height
        scale = 1.0
        if size != new_size:
            if {size, new_size} != {(18288000, 10287000), (12192000, 6858000)}:
                raise VerificationError("PowerPoint save refused, collateral canvas change")
            scale = prs.slide_width / self.prs.slide_width
            self.unverified.append("Visual fidelity after full-HD conversion")
        for number, (prior, slide) in enumerate(zip(self.retained, slides, strict=True), 1):
            if prior != number - 1:
                self.scope.requested.add(str(slide.part.partname).lstrip("/"))
            if prior is None and self.projection is None and self.svg_slide is None:
                continue  # History snapshot.
            # Inserts have no original, even if they occupy a previous slide's
            # position. Compare them solely with the independent projection.
            if prior is not None:
                original = originals[prior]
            else:
                original = None if self.inserted else originals[number - 1]
            reference = (
                self.projection if prior is None and self.projection is not None else original
            )
            if links_of(reference.part) != links_of(slide.part):
                self.collateral.append(f"link target slide {number}")
            if prior is None and self.submitted_dependencies is not None:
                expected = self.submitted_dependencies
                actual = dependencies_of(slide.part, 1)
            else:
                expected = dependencies_of(original.part, min(1, scale))
                actual = dependencies_of(slide.part, min(1, 1 / scale))
            if expected != actual:
                self.collateral.append(f"chart or notes slide {number}")
            if prior is None and self.projection is not None:
                self._check_objects(original, slide, number)
                continue
            old = original.part
            drawing = self.svg_slide if prior is None else old.blob
            if drawing is None or not _same_slide(drawing, slide.part.blob, scale):
                self.collateral.append(f"slide {number}")
            self._check_retained_pictures(old, slide.part, number)

        notes_changed = any(s.has_notes_slide for s in originals) != any(
            s.has_notes_slide for s in slides
        )
        structure_changed = (
            len(slides) != len(originals)
            or scale != 1
            or notes_changed
            # Notes on an earlier slide than before move the notes master among the
            # relationships, and with it the numbers that the presentation names.
            or prs.part.blob != self.prs.part.blob
            or prs.part.rels.xml != self.prs.part.rels.xml
        )
        if structure_changed and _presentation_settings(
            self.prs, resize=scale != 1, notes_changed=notes_changed
        ) != _presentation_settings(prs, resize=scale != 1, notes_changed=notes_changed):
            self.collateral.append("presentation settings or relationships")
            return
        self._bind_parts(prs, structure_changed, notes_changed)

    def _check_retained_pictures(self, old: Any, new: Any, number: int) -> None:
        """Only an undo or redo may restore a recorded image on a retained slide."""
        images, saved = pictures_of(old), pictures_of(new)
        if images != saved:
            if images.keys() == saved.keys() and all(
                images[key] == data or sha256(data).hexdigest() in self.restored_pictures
                for key, data in saved.items()
            ):
                self.requested.append(f"restore picture slide {number}")
            else:
                self.collateral.append(f"picture slide {number}")

    def _bind_parts(self, prs: Any, structure_changed: bool, notes_changed: bool) -> None:
        # The compiler can renumber resources, notes, and relationships when
        # slides move. Themes, masters, layouts and other parts remain protected.
        parts = list(prs.part.package.iter_parts())
        if _inherited_pictures(list(self.prs.part.package.iter_parts())) != _inherited_pictures(
            parts
        ):
            self.collateral.append("inherited template picture")
            return
        plan = self.planned
        prefixes = (
            "ppt/slides/",
            "ppt/notesSlides/",
            "ppt/media/",
            "ppt/charts/",
            "ppt/embeddings/",
        )
        # A first or last speaker note adds or retires its master and theme.
        with ZipFile(BytesIO(self.original)) as package:
            names = set(package.namelist())
        emitted = {str(p.partname).lstrip("/") for p in parts}
        note_parts = {
            name
            for name in names ^ emitted
            if notes_changed and name.startswith(("ppt/notesMasters/", "ppt/theme/"))
        }
        for name in names:
            if name.startswith(prefixes) or name in note_parts:
                plan[name] = None
        for part in parts:
            name = str(part.partname).lstrip("/")
            if (
                name.startswith(prefixes)
                or name in note_parts
                or (part is prs.part and structure_changed)
            ):
                plan[name] = part.blob
                if part.rels:
                    plan[str(part.partname.rels_uri).lstrip("/")] = part.rels.xml
        plan["[Content_Types].xml"] = etree.tostring(_ContentTypesItem.xml_for(parts))
        self.scope.consequences.update(plan)

    def verify(self, candidate: Path) -> Receipt:
        # Let build checks report a stale asset or invalid source first.
        if self.collateral:
            raise VerificationError(
                "PowerPoint save refused, collateral changes: " + ", ".join(self.collateral)
            )
        if not self.planned:
            raise VerificationError("Missing panel build plan")
        receipt = self.scope.verify(self.original, candidate.read_bytes(), self.planned)
        # A no-op must not claim that a named object changed. Translate the
        # verified part locations back to the caller's stable source identifiers.
        if receipt["requested"] or receipt["allowed_consequences"]:
            receipt["requested"] = self.requested
        receipt["unverified"] = self.unverified
        return receipt
